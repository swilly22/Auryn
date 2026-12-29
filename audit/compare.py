"""Compare two dumps (a = incremental, b = fresh full). argv: a.json b.json [--quiet]"""
import json
import sys
from collections import Counter

a, b = (json.load(open(p)) for p in sys.argv[1:3])
TEST_KEYS = ("is_test", "test_ids", "last_failed", "last_skipped", "_cases", "_failed_cases", "_skipped_cases",
             "_failed_ids", "_gone_ran")
out = {}


def tests(d):
    return {n: v for n, v in d["nodes"].items() if v.get("is_test") is True}


ta, tb = tests(a), tests(b)
out["tests_only_inc"] = sorted(set(ta) - set(tb))
out["tests_only_full"] = sorted(set(tb) - set(ta))
prop_diffs = Counter()
prop_examples = {}
for n in set(ta) & set(tb):
    for k in TEST_KEYS:
        va, vb = ta[n].get(k), tb[n].get(k)
        if isinstance(va, list):
            va = sorted(va)
        if isinstance(vb, list):
            vb = sorted(vb)
        if va != vb and not (va in (None, False, []) and vb in (None, False, [])):
            prop_diffs[k] += 1
            prop_examples.setdefault(k, []).append((n, va, vb))
    sa = {e.split(" ", 1)[1] for e in ta[n].get("test_secs") or []}
    sb = {e.split(" ", 1)[1] for e in tb[n].get("test_secs") or []}
    if sa != sb:
        prop_diffs["test_secs_ids"] += 1
        prop_examples.setdefault("test_secs_ids", []).append((n, sorted(sa), sorted(sb)))
out["test_prop_diffs"] = dict(prop_diffs)
out["test_prop_examples"] = {k: v[:5] for k, v in prop_examples.items()}
# COVERS
ca, cb = a["covers"], b["covers"]
missing, extra, only_diff = {}, {}, 0
for t in set(ca) | set(cb):
    fa, fb = set(ca.get(t, {})), set(cb.get(t, {}))
    if fb - fa:
        missing[t] = sorted(fb - fa)
    if fa - fb:
        extra[t] = sorted(fa - fb)
    for f in fa & fb:
        if (ca[t][f] or {}).get("_only") != (cb[t][f] or {}).get("_only"):
            only_diff += 1
out["covers_inc"] = sum(len(v) for v in ca.values())
out["covers_full"] = sum(len(v) for v in cb.values())
out["tests_missing_edges"] = len(missing)
out["missing_edges"] = sum(len(v) for v in missing.values())
out["tests_extra_edges"] = len(extra)
out["extra_edges"] = sum(len(v) for v in extra.values())
out["only_diffs"] = only_diff
out["missing_examples"] = {t: v[:6] for t, v in sorted(missing.items())[:8]}
out["extra_examples"] = {t: v[:6] for t, v in sorted(extra.items())[:8]}
out["missing_all"] = missing
out["extra_all"] = extra
# flags on non-test nodes
FLAGS = ("_order_dependent", "_order_check", "_import_time", "_order_scope", "_lost_tests")
for k in FLAGS:
    fa = {n: v.get(k) for n, v in a["nodes"].items() if v.get(k) not in (None, False, [])}
    fb = {n: v.get(k) for n, v in b["nodes"].items() if v.get(k) not in (None, False, [])}
    d = {n: (fa.get(n), fb.get(n)) for n in set(fa) | set(fb)
         if (sorted(fa[n]) if isinstance(fa.get(n), list) else fa.get(n)) !=
         (sorted(fb[n]) if isinstance(fb.get(n), list) else fb.get(n))}
    if d:
        out["flag_" + k] = dict(sorted(d.items())[:10])
        out["flag_" + k + "_n"] = len(d)
# Project nodes
for n, v in b["nodes"].items():
    if "Project" in v["labels"]:
        va = a["nodes"].get(n, {})
        diff = {k: (va.get(k), v.get(k)) for k in set(va) | set(v) if k != "labels" and va.get(k) != v.get(k)}
        if diff:
            out["project_diff"] = diff
if "--quiet" in sys.argv:
    for k in ("missing_all", "extra_all"):
        out.pop(k)
print(json.dumps(out, indent=1, default=str))
