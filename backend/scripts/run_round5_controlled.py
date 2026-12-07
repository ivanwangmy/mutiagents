"""Round-5 experiment driver. Hard HTTP quota applies only in this process.

No Provider settings, retry policies, cases, rules or judge files are changed.
"""
from __future__ import annotations
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/r6_eval'
FREEZE=DATA/'round5_freeze.json'
LEDGER=DATA/'round5_budget.json'


def read(p):
    return json.loads(p.read_text(encoding='utf-8'))


class ExperimentBudgetExhausted(BaseException):
    pass


async def worker(args):
    sys.path.insert(0,str(ROOT))
    # A self-contained original-app runtime has a different __file__ root.
    # Load the same local configuration without copying or logging credentials;
    # explicit isolated DATABASE_URL and disabled memories take precedence.
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env',override=False)
    if args.phase=='fresh-before':
        sys.path.insert(0,str(DATA/'round5_baseline_runtime'))
    from urllib.parse import urlparse
    from openai._base_client import AsyncHttpxClientWrapper
    from app.core.config import settings
    import evaluation.runner as runner
    from evaluation.loader import load_all_cases
    from evaluation.schema import validate_case
    from app.agents.registry import registry
    from app.memory.runtime import memory_runtime
    frozen=read(FREEZE)
    if args.group=='fresh':
        cases=read(DATA/'round5_fresh_freeze.json')['fresh_cases']
    else:
        cases=frozen['holdout_cases'] if args.group=='holdout' else [c for c in load_all_cases() if c['case_id'] in frozen['known_cases']]
    for c in cases:
        assert not validate_case(c),validate_case(c)
    # Use the unmodified Harness on a separate frozen dataset, without writing
    # files into its registered cases directory or changing its scoring rules.
    runner.load_all_cases=lambda:cases
    original_case=runner.run_case
    partial=[]
    async def save_each_case(*a,**kw):
        row=await original_case(*a,**kw)
        partial.append(row)
        args.output.with_suffix('.partial.json').write_text(json.dumps({
            'status':'partial_until_dataset_complete','results':partial,
            'runtime':{'provider':settings.model_provider,'model':settings.model_name,
                'base_url':settings.model_base_url,'judge_prompt_version':'r6.3'}},
            ensure_ascii=False,indent=2),encoding='utf-8')
        return row
    runner.run_case=save_each_case
    send=AsyncHttpxClientWrapper.send
    host=urlparse(settings.model_base_url).hostname
    async def quota_send(client,request,*a,**kw):
        if request.url.host==host:
            ledger=read(LEDGER)
            if ledger['attempts']>=ledger['limit']:
                raise ExperimentBudgetExhausted()
            ledger['attempts']+=1
            ledger['by_run'][args.output.name]=ledger['by_run'].get(args.output.name,0)+1
            LEDGER.write_text(json.dumps(ledger,indent=2),encoding='utf-8')
        return await send(client,request,*a,**kw)
    AsyncHttpxClientWrapper.send=quota_send
    registry.load()
    await memory_runtime.start()
    try:
        await runner.run_dataset(runner.RunOptions(mode='real',keep_data=True,output=args.output))
    except ExperimentBudgetExhausted:
        # Save every task completed so far: run_case writes DB records, which
        # remain even if the dataset could not write its final summary.
        args.output.with_suffix('.budget_exhausted.json').write_text(json.dumps({
            'status':'budget_exhausted','quality_score':None,'database':os.environ['DATABASE_URL'],
            'message':'Stopped before additional HTTP request. Inspect SQLite for completed tasks.'}),encoding='utf-8')
        print('Experiment HTTP budget exhausted; no placeholder quality score.')
    finally:
        AsyncHttpxClientWrapper.send=send
        runner.run_case=original_case
        await memory_runtime.stop()


def main():
    p=argparse.ArgumentParser()
    p.add_argument('phase',choices=['before','after','fresh-before','fresh-after'])
    p.add_argument('--worker',action='store_true')
    p.add_argument('--group',choices=['known','holdout','fresh'])
    p.add_argument('--output',type=Path)
    p.add_argument('--tag',default='')
    args=p.parse_args()
    if args.worker:
        asyncio.run(worker(args));return
    frozen=read(FREEZE)
    assert all(c.isalnum() or c in '_-' for c in args.tag)
    suffix=('_'+args.tag) if args.tag else ''
    manifest_path=DATA/f'round5_{args.phase}{suffix}_manifest.json'
    assert not manifest_path.exists(),'Refuse to overwrite experiment'
    if args.phase=='before':
        assert all(hashlib.sha256((ROOT/k).read_bytes()).hexdigest()==v for k,v in frozen['files'].items()),'Baseline code changed'
    if not LEDGER.exists():
        LEDGER.write_text(json.dumps({'limit':120,'attempts':0,'by_run':{}}),encoding='utf-8')
    files={k:hashlib.sha256(((DATA/'round5_baseline_runtime'/k)
        if args.phase=='fresh-before' and k.replace('\\','/').startswith('app/') else ROOT/k).read_bytes()).hexdigest() for k in frozen['files']}
    for path in [ROOT/'app/agents/evidence_semantics.py']:
        if path.exists() and args.phase!='fresh-before':files[str(path.relative_to(ROOT))]=hashlib.sha256(path.read_bytes()).hexdigest()
    manifest={'phase':args.phase,'freeze_sha256':hashlib.sha256(FREEZE.read_bytes()).hexdigest(),'files':files,'runs':[]}
    manifest_path.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    for group in (['fresh'] if args.phase.startswith('fresh-') else ['holdout'] if args.phase=='before' else ['known','holdout']):
        source=DATA/('round5_fresh_source.sqlite3' if group=='fresh' else 'round5_holdout_source.sqlite3' if group=='holdout' else 'round3_temp_knowledge_2026-12-07.sqlite3')
        expected=read(DATA/'round5_fresh_freeze.json')['source_sha256'] if group=='fresh' else frozen['holdout_source_sha256' if group=='holdout' else 'source_sha256']
        assert hashlib.sha256(source.read_bytes()).hexdigest()==expected
        for repeat in (1,2):
            if read(LEDGER)['attempts']>=120:
                print('Quota reached; remaining runs omitted');return
            prefix=f'round5_{args.phase}_{group}{suffix}_run{repeat}'
            dbpath=DATA/f'{prefix}.sqlite3'
            output=DATA/f'{prefix}.json'
            log=DATA/f'{prefix}.log'
            assert not any(x.exists() for x in [dbpath,output,log])
            with sqlite3.connect(f'{source.as_uri()}?mode=ro',uri=True) as src,sqlite3.connect(dbpath) as dst:
                src.backup(dst)
            env=dict(os.environ,PYTHONIOENCODING='utf-8',DATABASE_URL=f'sqlite+aiosqlite:///{dbpath.as_posix()}',
                CHECKPOINTER_BACKEND='sqlite',MEMORY_EXTRACTION_ENABLED='false',EXPERIENCE_EXTRACTION_ENABLED='false',STUDENT_MEMORY_ENABLED='false')
            print(prefix+': started',flush=True)
            with log.open('x',encoding='utf-8') as stream:
                result=subprocess.run([sys.executable,'-u',str(Path(__file__).resolve()),args.phase,'--worker',
                    '--group',group,'--output',str(output)],cwd=ROOT,env=env,stdout=stream,stderr=subprocess.STDOUT)
            manifest['runs'].append({'group':group,'repeat':repeat,'output':output.name,'database':dbpath.name,
                'source_sha256':expected,'exit_code':result.returncode})
            manifest_path.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
            if output.exists():
                rows=read(output)['results']
                # An early driver used the public httpx class, while this SDK
                # actually subclasses httpx2. Reconcile preserved diagnostics;
                # never pretend the first run was gated by the corrected hook.
                observed=sum(len(r.get('model_diagnostics') or []) for r in rows)
                ledger=read(LEDGER)
                counted=ledger['by_run'].get(output.name,0)
                if observed>counted:
                    ledger['attempts']+=observed-counted
                    ledger['by_run'][output.name]=observed
                    ledger.setdefault('reconciled_runs',[]).append(output.name)
                    LEDGER.write_text(json.dumps(ledger,indent=2),encoding='utf-8')
                for row in rows:
                    print(row['case_id'],row['status'],row.get('judge_score'),flush=True)
            print(prefix+f': exit {result.returncode}',flush=True)
            if result.returncode:raise SystemExit(result.returncode)


if __name__=='__main__':main()
