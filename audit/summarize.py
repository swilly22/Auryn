import json, subprocess, sys, os
D = sys.argv[1]
i = 0
while os.path.exists(f"{D}/out/step-{i:03d}.json"):
    st = json.load(open(f"{D}/out/step-{i:03d}.json"))
    a, b = f"{D}/out/{i:03d}-push.json", f"{D}/out/{i:03d}-full.json"
    if os.path.exists(a) and os.path.exists(b):
        r = json.loads(subprocess.run([sys.executable, os.path.dirname(__file__) + "/compare.py", a, b, "--quiet"],
                                      capture_output=True, text=True).stdout)
        summ = open(f"{D}/jobs/{i:03d}-push/summary.md").read().splitlines()[1][:70] if os.path.exists(f"{D}/jobs/{i:03d}-push/summary.md") else "?"
        print(i, st["commit"][:8], "| miss_edges", r["missing_edges"], "in", r["tests_missing_edges"], "tests | extra",
              r["extra_edges"], "| only+", r["tests_only_inc"].__len__(), "only-", len(r["tests_only_full"]),
              "| props", r["test_prop_diffs"], "| flags", {k: v for k, v in r.items() if k.endswith("_n")},
              "| proj", list(r.get("project_diff", {}).keys()), "|", summ)
    i += 1
