"""Isolated repeated real runs; no modifications to cases, materials or judge."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/r6_eval'
SOURCE = DATA / 'round3_temp_knowledge_2026-12-07.sqlite3'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('condition', choices=['before', 'after', 'refined', 'final', 'verified'])
    args = parser.parse_args()
    prefix = f'round4_{args.condition}_2026-12-07'
    snapshot = DATA / f'{prefix}_manifest.json'
    if snapshot.exists():
        raise SystemExit('Refusing to overwrite existing experiment')
    paths = sorted(set(ROOT.glob('app/agents/**/*.py')) | set(ROOT.glob('app/agents/**/*.md')) |
                   set(ROOT.glob('app/agents/**/*.yaml')) | set(ROOT.glob('evaluation/**/*.py')) |
                   set(ROOT.glob('evaluation/**/*.json')) | set(ROOT.glob('app/model/*.py')) |
                   set(ROOT.glob('app/tools/**/*.py')) | set(ROOT.glob('app/core/*diagnostic*.py')))
    manifest = {'condition': args.condition, 'source_database': str(SOURCE),
                'source_database_sha256': digest(SOURCE),
                'files': {str(p.relative_to(ROOT)): digest(p) for p in paths}, 'runs': []}
    snapshot.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    for repeat in (1, 2):
        target = DATA / f'{prefix}_run{repeat}.sqlite3'
        output = DATA / f'{prefix}_run{repeat}.json'
        log = DATA / f'{prefix}_run{repeat}.log'
        if target.exists() or output.exists() or log.exists():
            raise SystemExit('Refusing to overwrite run')
        with sqlite3.connect(f'{SOURCE.as_uri()}?mode=ro', uri=True) as src:
            with sqlite3.connect(target) as dst:
                src.backup(dst)
        env = dict(os.environ, PYTHONIOENCODING='utf-8',
                   DATABASE_URL=f'sqlite+aiosqlite:///./data/r6_eval/{target.name}',
                   CHECKPOINTER_BACKEND='sqlite', MEMORY_EXTRACTION_ENABLED='false',
                   EXPERIENCE_EXTRACTION_ENABLED='false', STUDENT_MEMORY_ENABLED='false')
        command = [sys.executable, '-u', '-m', 'evaluation.runner', '--mode', 'real',
                   '--case-id', 'DS-009', '--case-id', 'PK-002', '--case-id', 'TM-002',
                   '--keep-data', '--output', str(output)]
        print(f'{args.condition} repeat {repeat}: started', flush=True)
        with log.open('w', encoding='utf-8') as stream:
            result = subprocess.run(command, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
        manifest['runs'].append({'repeat': repeat, 'exit_code': result.returncode,
                                 'database': target.name, 'output': output.name, 'log': log.name})
        snapshot.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        if output.exists():
            data = json.loads(output.read_text(encoding='utf-8'))
            for row in data['results']:
                print(row['case_id'], row['status'], row.get('judge_score'), flush=True)
        print(f'{args.condition} repeat {repeat}: exit {result.returncode}', flush=True)


if __name__ == '__main__':
    main()
