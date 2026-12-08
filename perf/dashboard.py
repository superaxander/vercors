#!/usr/bin/env python3
"""Generate an offline HTML dashboard from the append-only JSONL results."""
import html
import json
import statistics
from pathlib import Path
from collections import defaultdict

root = Path(__file__).resolve().parent
records = [json.loads(line) for line in (root / 'results.jsonl').read_text().splitlines() if line.strip()]
groups = defaultdict(list)
backend_groups = defaultdict(list)
for r in records:
    if r.get('kind') == 'backend-only':
        backend_groups[(r['label'], r['snapshot_revision'], r['verifiers'])].append(r)
    else:
        groups[(r['label'], r['revision'], r['jfr_enabled'])].append(r)

def esc(x):
    return html.escape(str(x))

def median(items):
    return f'{statistics.median(items):.2f}' if items else '—'

rows = []
for (label, rev, jfr), runs in groups.items():
    valid = [r for r in runs if r['verified'] and r['frontend']['exit_code'] == 0 and r['backends'] and all(b['exit_code'] == 0 and b.get('verified', 'finished verification successfully' in r['backend_logs'][i]) for i, b in enumerate(r['backends']))]
    def med(key, unit=1):
        return median([r[key]['seconds'] / unit for r in valid])
    rows.append(f'<tr><td>{esc(label)}</td><td>{esc(rev[:12])}</td><td>{jfr}</td><td>{len(valid)}/{len(runs)}</td><td>{med("full")}</td><td>{med("frontend")}</td><td>{median([sum(b["seconds"] for b in r["backends"]) for r in valid])}</td><td>{median([r["full"]["peak_tree_rss_bytes"] / 1048576 for r in valid])}</td><td>{median([r["frontend"]["peak_tree_rss_bytes"] / 1048576 for r in valid])}</td><td>{median([max(b["peak_tree_rss_bytes"] for b in r["backends"]) / 1048576 for r in valid])}</td></tr>')
backend_rows = []
for (label, rev, verifiers), runs in backend_groups.items():
    valid = [r for r in runs if r['verified']]
    backend_rows.append(f'<tr><td>{esc(label)}</td><td>{esc(rev[:12])}</td><td>{verifiers}</td><td>{len(valid)}/{len(runs)}</td><td>{median([sum(b["seconds"] for b in r["backends"]) for r in valid])}</td><td>{median([max(b["peak_tree_rss_bytes"] for b in r["backends"]) / 1048576 for r in valid])}</td></tr>')
profiles = []
for r in records:
    if 'jfr' not in r:
        continue
    j = r['jfr']
    n = j['execution_samples']
    comps = ', '.join(f'{esc(k)} {v} ({100*v/n:.1f}%)' for k, v in sorted(j['self_components'].items(), key=lambda x: -x[1])) if n else 'no samples'
    frames = ''.join(f'<li>{esc(k)}: {v} ({100*v/n:.1f}%)</li>' for k, v in sorted(j['top_self_frames'].items(), key=lambda x: -x[1])[:10]) if n else ''
    profiles.append(f'<h3>{esc(r["label"])} {esc(r["id"])} — {n} samples</h3><p>{comps}</p><ol>{frames}</ol>')
page = '''<!doctype html><html><head><meta charset="utf-8"><title>VerCors performance</title><style>body{font:15px system-ui;margin:2em;max-width:1200px}table{border-collapse:collapse}td,th{border:1px solid #aaa;padding:.5em;text-align:left}th{background:#eee}code{word-break:break-all}</style></head><body><h1>VerCors performance</h1><p>Median seconds and sampled peak process-tree RSS (MiB). Frontend and backend are separate invocations; do not add them to derive full runtime. JFR runs have profiling overhead. Compare only matching environment, input and flags. Inspect raw JSONL for per-run variation and failures.</p><table><tr><th>Label</th><th>Revision</th><th>JFR</th><th>Valid / total</th><th>Full s</th><th>Frontend s</th><th>Standalone backend s (sum)</th><th>Full peak MiB</th><th>Frontend peak MiB</th><th>Backend peak MiB (max)</th></tr>''' + ''.join(rows) + '</table><h2>Backend-only snapshots</h2><p>Standalone Silicon, median across successful runs; multiple VPR files are run sequentially. Profiled Z3 traces are not timed here.</p><table><tr><th>Label</th><th>Snapshot revision</th><th>Verifiers</th><th>Valid / total</th><th>Backend s (sum)</th><th>Peak tree MiB (max)</th></tr>' + ''.join(backend_rows) + '</table><h2>JFR execution samples (self)</h2><p>Sample proportions are not wall-clock percentages; multi-threaded activity and native solver work distort the comparison.</p>' + ''.join(profiles) + '</body></html>'
(root / 'dashboard.html').write_text(page)
print(root / 'dashboard.html')
