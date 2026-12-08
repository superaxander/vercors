#!/usr/bin/env python3
"""Prepare Viper snapshots separately, then benchmark only standalone Silicon."""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import uuid

from bench import ROOT, ART, RESULTS, INPUT, FLAGS, cmd_output, run

RUNNER = ROOT / 'out/vercors/main/runScript.dest'
Z3 = ROOT / 'res/universal/deps/unix/z3/bin/z3'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def append(record):
    with RESULTS.open('a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(record, sort_keys=True) + '\n')
        f.flush()
        os.fsync(f.fileno())

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--prepare', action='store_true', help='generate a snapshot, do not measure Silicon')
    p.add_argument('--manifest', type=Path, help='prepared snapshot manifest')
    p.add_argument('--label', required=True)
    p.add_argument('--repetitions', type=int, default=5)
    p.add_argument('--verifiers', type=int, default=1)
    p.add_argument('--timeout', type=int, default=600)
    p.add_argument('--memory-limit-mib', type=int, default=3700)
    args = p.parse_args()
    if args.repetitions < 1 or args.verifiers < 1:
        p.error('positive repetitions and verifier count required')
    if cmd_output(['git', 'status', '--porcelain', '--untracked-files=no']):
        sys.exit('Commit tracked changes before generating or benchmarking')
    env = os.environ.copy()
    env['PATH'] = '/workspace/bin:' + env['PATH']
    env.pop('JAVA_TOOL_OPTIONS', None)
    rev = cmd_output(['git', 'rev-parse', 'HEAD'])
    branch = cmd_output(['git', 'branch', '--show-current'])
    ident = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
    if args.prepare:
        directory = ART / ('snapshot-' + ident)
        directory.mkdir(parents=True)
        prefix = directory / 'program'
        command = ['bash', str(RUNNER / 'vercors'), *FLAGS, str(INPUT), '--skip-backend', '--backend-file-base', str(prefix)]
        result = run(command, env, directory / 'generation.log', args.timeout, args.memory_limit_mib * 1048576)
        files = sorted(directory.glob('program-*.vpr'))
        if result['exit_code'] != 0 or not files:
            sys.exit('Generation failed; see ' + result['log'])
        manifest = {'schema': 1, 'source_revision': rev, 'source_branch': branch,
                    'input_sha256': sha(INPUT), 'generation': result,
                    'files': [{'path': str(f.relative_to(ROOT)), 'sha256': sha(f)} for f in files]}
        path = directory / 'manifest.json'
        path.write_text(json.dumps(manifest, indent=2) + '\n')
        print(path)
        return
    if not args.manifest:
        p.error('--manifest required unless --prepare')
    manifest = json.loads(args.manifest.read_text())
    files = [ROOT / f['path'] for f in manifest['files']]
    if not files or any(sha(f) != meta['sha256'] for f, meta in zip(files, manifest['files'])):
        sys.exit('Snapshot hash mismatch')
    for iteration in range(1, args.repetitions + 1):
        ident = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
        directory = ART / ('backend-' + ident)
        directory.mkdir(parents=True)
        backs = []
        for i, f in enumerate(files):
            command = ['bash', str(RUNNER / 'silicon'), '--logLevel', 'ERROR', '--z3Exe', str(Z3), '--numberOfParallelVerifiers', str(args.verifiers), str(f)]
            result = run(command, env, directory / f'backend-{i}.log', args.timeout, args.memory_limit_mib * 1048576)
            text = (directory / f'backend-{i}.log').read_text(errors='replace')
            result['verified'] = result['exit_code'] == 0 and 'finished verification successfully' in text
            backs.append(result)
        record = {'schema': 2, 'kind': 'backend-only', 'id': ident,
                  'timestamp_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  'label': args.label, 'iteration': iteration, 'revision': rev, 'branch': branch,
                  'snapshot': str(args.manifest.resolve().relative_to(ROOT)), 'snapshot_revision': manifest['source_revision'],
                  'input_sha256': manifest['input_sha256'], 'vpr_sha256': [meta['sha256'] for meta in manifest['files']],
                  'verifiers': args.verifiers, 'backends': backs, 'verified': all(b['verified'] for b in backs),
                  'environment': {'platform': platform.platform(), 'cpu_count': os.cpu_count(),
                                  'affinity': sorted(os.sched_getaffinity(0)), 'java': cmd_output(['java', '-version']),
                                  'z3_sha256': sha(Z3), 'path': env['PATH']}}
        append(record)
        print(json.dumps({'id': ident, 'verified': record['verified'], 'backend_seconds': [b['seconds'] for b in backs]}), flush=True)
        if not record['verified']:
            sys.exit('Backend trial failed; record retained')

if __name__ == '__main__':
    main()
