"""Dump a graph's coverage state to JSON. argv: repo path, graph name, out file."""
import json
import sys

from auryn import cli

path, name, out = sys.argv[1:4]
_, g, project = cli._repo_graph(path, name, None, None, None, None, None, None)
SKIP = {"source", "doc", "embedding", "_fingerprint", "_body_hash"}
nodes = {}
for nid, labels, props in g.ro_query("MATCH (n) RETURN n.id, labels(n), properties(n)").result_set:
    keep = {k: v for k, v in props.items()
            if k not in SKIP and (k.startswith("_") or k in ("is_test", "test_ids", "last_failed", "last_skipped",
                                                              "test_secs", "coverage_commit", "commit_sha"))}
    if keep:
        nodes[nid] = {"labels": [l for l in labels if l != "Entity"], **keep}
edges = {}
for t, f, props in g.ro_query("MATCH (t)-[c:COVERS]->(f) RETURN t.id, f.id, properties(c)").result_set:
    edges.setdefault(t, {})[f] = props or {}
all_ids = [r[0] for r in g.ro_query("MATCH (n) WHERE n.id IS NOT NULL RETURN n.id").result_set]
json.dump({"nodes": nodes, "covers": edges, "n_nodes": len(all_ids)}, open(out, "w"), sort_keys=True, default=str)
print(f"dumped {len(nodes)} flagged nodes, {sum(len(v) for v in edges.values())} COVERS edges")
