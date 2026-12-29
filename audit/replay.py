"""Replay a repo's first-parent history through the GitHub Action's own run.sh.

Per commit C (parent P on the replayed line):
  pr    : run.sh as a pull_request whose change is P..C, from the incremental graph (state/graph)
  full  : run.sh as a workflow_dispatch with no cached graph -> a fresh full recording at C
  push  : run.sh as a push to the default branch, cache = state/graph (the incremental chain)
Dumps both graphs after each commit.

argv: config json path
"""
import json
import os
import shutil
import subprocess
import sys
import time

cfg = json.load(open(sys.argv[1]))
D = cfg["dir"]                       # output dir for this replay
REPO = cfg["repo"]                   # work clone
commits = cfg["commits"]             # oldest first
ACTION = cfg["action"]
VENV = cfg["venv"]
TVENV = cfg["tvenv"]
S = os.path.dirname(os.path.abspath(__file__))
os.makedirs(f"{D}/state/graph", exist_ok=True)
os.makedirs(f"{D}/out", exist_ok=True)
os.makedirs(f"{D}/home", exist_ok=True)

base_env = {
    "HOME": f"{D}/home",
    "PATH": (cfg["auryn_bin"] + ":" if cfg.get("auryn_bin") else "") + f"{TVENV}/bin:{VENV}/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
    "LANG": "en_US.UTF-8",
    "GITHUB_ACTION_PATH": ACTION,
    "GITHUB_REPOSITORY": cfg["github_repository"],
    "DEFAULT_BRANCH": "main",
    "GRAPH": cfg.get("graph", "g"),
    "TTL": "7d",
    "RUN_ALL_ABOVE": str(cfg.get("run_all_above", 90)),
    "FULL_RECORDING": cfg.get("full_recording", "any"),
    "JOBS": str(cfg.get("jobs", 4)),
    "RUNNERS": cfg.get("runners", ""),
    "TELEMETRY": "off",
    "COMMENT": "false",
    "FDB_HOST": "", "FDB_PORT": "6379", "FDB_USER": "", "FDB_PASS": "", "FDB_SSL": "false",
    "TOKEN": "", "GITHUB_API_URL": "http://127.0.0.1:9", "GITHUB_SERVER_URL": "http://127.0.0.1:9",
    "GITHUB_RUN_ATTEMPT": "1", "FETCH_RETRY_SECS": "0",
    "AURYN_EMBED": "0", "AURYN_AUTO_INSTALL": "0",
}
if cfg.get("keep_home"):
    base_env["HOME"] = os.environ["HOME"]
if cfg.get("inherit_path"):
    base_env["PATH"] += ":" + os.environ.get("PATH", "")
for k in ("PYTEST_ADDOPTS", "AURYN_FORKED_SAFE"):
    if k in cfg:
        base_env[k] = cfg[k]
for k in ("UV_CACHE_DIR", "UV_PYTHON_INSTALL_DIR", "UV_PYTHON"):
    if os.environ.get(k):
        base_env[k] = os.environ[k]


def git(*a, check=True):
    return subprocess.run(["git", "-C", REPO, *a], capture_output=True, text=True, check=check).stdout.strip()


def job(name, event, sha, graph_dir, extra=None, dump_graph=True):
    rt = f"{D}/jobs/{name}"
    shutil.rmtree(rt, ignore_errors=True)
    os.makedirs(rt)
    os.symlink(VENV, f"{rt}/auryn-venv")
    env = dict(base_env, RUNNER_TEMP=rt, GITHUB_OUTPUT=f"{rt}/out.txt", GITHUB_STEP_SUMMARY=f"{rt}/summary.md",
               GITHUB_RUN_ID=str(abs(hash(name)) % 10**9), GITHUB_SHA=sha, EVENT=event, EVENT_ACTION="",
               GRAPH_DIR=graph_dir, PR="", BASE_SHA="", PR_HEAD_SHA="",
               GITHUB_REF="refs/heads/main", GITHUB_EVENT_PATH="/dev/null")
    env.update(extra or {})
    t0 = time.time()
    p = subprocess.run(["bash", f"{ACTION}/scripts/run.sh"], cwd=REPO, env=env, capture_output=True, text=True)
    secs = round(time.time() - t0, 1)
    open(f"{rt}/log.txt", "w").write(p.stdout + "\n----STDERR----\n" + p.stderr)
    res = {"rc": p.returncode, "secs": secs}
    if dump_graph and p.returncode == 0:
        d = subprocess.run([f"{VENV}/bin/python", f"{S}/dump.py", REPO, env["GRAPH"], f"{D}/out/{name}.json"],
                           cwd=REPO, env=dict(env, AURYN_HOME=f"{rt}/auryn-home"), capture_output=True, text=True)
        res["dump"] = (d.stdout + d.stderr)[-500:]
    subprocess.run([f"{VENV}/bin/auryn", "stop"], cwd=REPO, env=dict(env, AURYN_HOME=f"{rt}/auryn-home"),
                   capture_output=True, text=True)
    # the job's home is gone with the job (the server too)
    shutil.rmtree(f"{rt}/auryn-home", ignore_errors=True)
    return res, p.stdout


start = cfg.get("start", 0)
for i in range(start, len(commits)):
    C = commits[i]
    rec = {"i": i, "commit": C}
    if os.path.exists(f"{D}/out/step-{i:03d}.json"):
        continue
    git("checkout", "-q", "-f", "--detach", C)
    git("clean", "-q", "-fdx", "-e", ".venv")
    if cfg.get("pytest_addopts_auto"):
        pp = open(f"{REPO}/pyproject.toml").read() if os.path.exists(f"{REPO}/pyproject.toml") else ""
        base_env["PYTEST_ADDOPTS"] = "-q" if '"-v' in pp or "'-v" in pp else ""
    if cfg.get("pre_cmd"):
        subprocess.run(cfg["pre_cmd"], shell=True, cwd=REPO, check=True)
    if i > 0:
        P = commits[i - 1]
        # a pull request P..C: HEAD is C, not GitHub's merge of PR_HEAD_SHA -> base = BASE_SHA
        r, out = job(f"{i:03d}-pr", "pull_request", C, f"{D}/state/graph",
                     {"EVENT_ACTION": "synchronize", "PR": "1", "BASE_SHA": P, "PR_HEAD_SHA": "0" * 40,
                      "GITHUB_REF": "refs/pull/1/merge"}, dump_graph=False)
        rec["pr"] = r
        txt = out
        try:
            sel = json.JSONDecoder().raw_decode(txt[txt.index('{"'):])[0] if '{"' in txt else None
        except Exception:
            sel = None
        rec["pr_sel"] = sel
        outs = open(f"{D}/jobs/{i:03d}-pr/out.txt").read() if os.path.exists(f"{D}/jobs/{i:03d}-pr/out.txt") else ""
        rec["pr_outputs"] = outs[-3000:]
    if cfg.get("full_every", 1) and (i % cfg.get("full_every", 1) == 0 or i == len(commits) - 1):
        fd = f"{D}/jobs/{i:03d}-fullgraph"
        shutil.rmtree(fd, ignore_errors=True)
        r, _ = job(f"{i:03d}-full", "workflow_dispatch", C, fd)
        rec["full"] = r
        shutil.rmtree(fd, ignore_errors=True)
    git("checkout", "-q", "-f", "--detach", C)
    git("clean", "-q", "-fdx", "-e", ".venv")
    r, _ = job(f"{i:03d}-push", "push", C, f"{D}/state/graph")
    rec["push"] = r
    if r["rc"] == 0 and (cfg.get("keep_stores", True) or i == len(commits) - 1):
        shutil.copy(f"{D}/state/graph/store.db", f"{D}/out/store-{i:03d}.db")
    json.dump(rec, open(f"{D}/out/step-{i:03d}.json", "w"), indent=1, default=str)
    print(i, C[:10], {k: (v.get("rc"), v.get("secs")) for k, v in rec.items() if isinstance(v, dict) and "rc" in v},
          flush=True)
