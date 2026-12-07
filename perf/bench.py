#!/usr/bin/env python3
"""Run reproducible, independent end-to-end, frontend and standalone backend trials."""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / 'perf' / 'artifacts'
RESULTS = ROOT / 'perf' / 'results.jsonl'
INPUT = ROOT / 'examples/concepts/c/xor_linked_list.c'
FLAGS = ['--target', 'x86_64-linux-unknown', '--no-smoke-checks', '--opaque-bitwise-operators', '--debug-mode']


def cmd_output(cmd):
    return subprocess.check_output(cmd, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def memory_tree(root):
    # Approximate simultaneous tree RSS; includes shared pages multiple times.
    processes = {}
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():
            continue
        try:
            stat = (p / 'stat').read_text().rsplit(')', 1)[1].split()
            processes[int(p.name)] = (int(stat[1]), int(stat[21]) * os.sysconf('SC_PAGE_SIZE'))
        except (OSError, ValueError, IndexError):
            pass
    descendants = {root}
    while True:
        new = descendants | {pid for pid, (ppid, _) in processes.items() if ppid in descendants}
        if new == descendants:
            break
        descendants = new
    return sum(processes[pid][1] for pid in descendants if pid in processes)


def run(cmd, env, log, timeout, memory_limit):
    peak = [0]
    memory_killed = [False]
    start = time.monotonic()
    with log.open('w') as output:
        p = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
        def sample():
            while p.poll() is None:
                peak[0] = max(peak[0], memory_tree(p.pid))
                if memory_limit and peak[0] > memory_limit:
                    memory_killed[0] = True
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    break
                time.sleep(.05)
        t = threading.Thread(target=sample, daemon=True)
        t.start()
        timed_out = False
        try:
            p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
        t.join()
    return {'command': cmd, 'seconds': round(time.monotonic() - start, 3),
            'peak_tree_rss_bytes': peak[0], 'exit_code': p.returncode,
            'timeout': timed_out, 'memory_limit_bytes': memory_limit,
            'memory_limit_exceeded': memory_killed[0], 'log': str(log.relative_to(ROOT))}


def jfr_summary(file):
    # Stream a depth-one text dump: a full JFR JSON dump can exceed gigabytes.
    counts = {}
    frames = {}
    events = 0
    first_frame = False
    with subprocess.Popen(['jfr', 'print', '--events', 'jdk.ExecutionSample', '--stack-depth', '1', str(file)], stdout=subprocess.PIPE, text=True) as proc:
        for line in proc.stdout:
            if line.startswith('jdk.ExecutionSample {'):
                events += 1
            elif line.strip() == 'stackTrace = [':
                first_frame = True
            elif first_frame:
                first_frame = False
                name = line.strip().split('(', 1)[0]
                if not name or name == ']':
                    continue
                frames[name] = frames.get(name, 0) + 1
                component = next((label for prefix, label in [('viper.silicon.', 'silicon'), ('vct.', 'vercors'), ('hre.', 'hre'), ('scala.', 'scala'), ('org.antlr.', 'antlr'), ('java.', 'java'), ('jdk.', 'java')] if name.startswith(prefix)), 'other')
                counts[component] = counts.get(component, 0) + 1
        if proc.wait() != 0:
            raise RuntimeError('jfr print failed')
    return {'execution_samples': events, 'self_components': counts,
            'top_self_frames': dict(sorted(frames.items(), key=lambda x: -x[1])[:30])}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--label', required=True)
    parser.add_argument('--repetitions', type=int, default=3)
    parser.add_argument('--jfr', action='store_true', help='profile full run (overhead affects timing)')
    parser.add_argument('--timeout', type=int, default=600)
    parser.add_argument('--memory-limit-mib', type=int, default=3700, help='kill process group above sampled tree RSS; 0 disables')
    args = parser.parse_args()
    if args.repetitions < 1:
        parser.error('repetitions must be positive')
    if cmd_output(['git', 'status', '--porcelain', '--untracked-files=no']):
        sys.exit('Commit tracked changes before benchmarking for reproducibility')
    runner = ROOT / 'out/vercors/main/runScript.dest'
    if not (runner / 'vercors').exists():
        sys.exit('Build first: ./mill -j 0 vercors.main.runScript')
    env = os.environ.copy()
    env['PATH'] = '/workspace/bin:' + env['PATH']
    env.pop('JAVA_TOOL_OPTIONS', None)
    revision = cmd_output(['git', 'rev-parse', 'HEAD'])
    branch = cmd_output(['git', 'branch', '--show-current'])
    for iteration in range(1, args.repetitions + 1):
        ident = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
        directory = ART / ident
        directory.mkdir(parents=True)
        prefix = directory / 'program'
        full_env = env.copy()
        jfr = directory / 'full.jfr'
        if args.jfr:
            full_env['JAVA_TOOL_OPTIONS'] = f'-XX:StartFlightRecording=filename={jfr},settings=profile,dumponexit=true'
        base = ['bash', str(runner / 'vercors'), *FLAGS, str(INPUT)]
        full = run(base, full_env, directory / 'full.log', args.timeout, args.memory_limit_mib * 1048576)
        front = run(base + ['--skip-backend', '--backend-file-base', str(prefix)], env, directory / 'frontend.log', args.timeout, args.memory_limit_mib * 1048576)
        files = sorted(directory.glob('program-*.vpr'))
        backs = []
        if front['exit_code'] == 0 and full['exit_code'] == 0:
            for i, file in enumerate(files):
                backs.append(run(['bash', str(runner / 'silicon'), '--logLevel', 'ERROR', '--z3Exe', str(ROOT / 'res/universal/deps/unix/z3/bin/z3'), str(file)], env, directory / f'backend-{i}.log', args.timeout, args.memory_limit_mib * 1048576))
                backs[-1]['verified'] = 'finished verification successfully' in (directory / f'backend-{i}.log').read_text(errors='replace')
        full_text = (directory / 'full.log').read_text(errors='replace')
        backend_texts = [(directory / f'backend-{i}.log').read_text(errors='replace') for i in range(len(backs))]
        record = {'schema': 1, 'id': ident, 'timestamp_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  'label': args.label, 'iteration': iteration, 'revision': revision, 'branch': branch,
                  'input_sha256': hashlib.sha256(INPUT.read_bytes()).hexdigest(),
                  'vpr_sha256': [hashlib.sha256(f.read_bytes()).hexdigest() for f in files],
                  'environment': {'platform': platform.platform(), 'cpu_count': os.cpu_count(), 'affinity': sorted(os.sched_getaffinity(0)), 'java': cmd_output(['java', '-version']), 'path': env['PATH']},
                  'jfr_enabled': args.jfr, 'full': full, 'frontend': front, 'backends': backs,
                  'verified': full['exit_code'] == 0 and 'Verification completed successfully.' in full_text,
                  'backend_logs': [s[-2000:] for s in backend_texts]}
        if args.jfr and jfr.exists() and jfr.stat().st_size:
            record['jfr_file'] = str(jfr.relative_to(ROOT))
            try:
                record['jfr'] = jfr_summary(jfr)
            except (RuntimeError, OSError) as e:
                record['jfr_error'] = str(e)
        RESULTS.parent.mkdir(parents=True, exist_ok=True)
        with RESULTS.open('a') as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.write(json.dumps(record, sort_keys=True) + '\n')
            f.flush()
            os.fsync(f.fileno())
        print(json.dumps({'id': ident, 'verified': record['verified'], 'full': full['seconds'], 'frontend': front['seconds'], 'backend': [b['seconds'] for b in backs]}), flush=True)
        if not record['verified'] or front['exit_code'] != 0 or not backs or any(b['exit_code'] != 0 or not b['verified'] for b in backs):
            sys.exit('Trial failed; see appended record and logs')

if __name__ == '__main__':
    main()
