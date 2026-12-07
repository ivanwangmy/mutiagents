"""Finite, isolated real runs. Existing evaluation rules and judge unchanged."""
from pathlib import Path
import argparse
import asyncio
import hashlib
import json
import os
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/'data/r6_eval/publication_fix'

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

async def worker(args):
    sys.path.insert(0,str(ROOT))
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env',override=False)
    if args.phase == 'before':
        sys.path.insert(0,str(DATA/'baseline/backend'))
    from openai._base_client import AsyncHttpxClientWrapper
    from urllib.parse import urlparse
    from app.core.config import settings
    from app.agents.registry import registry
    from app.memory.runtime import memory_runtime
    import evaluation.runner as runner
    from evaluation.schema import validate_case
    from quality_sprint_budget import ExperimentBudget, BudgetExhausted
    case = next(c for c in read(DATA/'freeze.json')[args.group+'_cases'] if c['case_id']==args.case)
    assert not validate_case(case),validate_case(case)
    runner.load_all_cases = lambda:[case]
    send = AsyncHttpxClientWrapper.send
    AsyncHttpxClientWrapper.send = ExperimentBudget(DATA/'budget.json',args.output.name).wrap(send,urlparse(settings.model_base_url).hostname)
    registry.load()
    await memory_runtime.start()
    try:
        await runner.run_dataset(runner.RunOptions(mode='real',keep_data=True,output=args.output))
    except BudgetExhausted as exc:
        args.output.with_suffix('.budget_exhausted.json').write_text(json.dumps({'status':'budget_exhausted','reason':str(exc),'quality_score':None},indent=2),encoding='utf-8')
    finally:
        AsyncHttpxClientWrapper.send = send
        await memory_runtime.stop()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('phase',choices=['before','after'])
    parser.add_argument('--group',choices=['known','independent'],default='known')
    parser.add_argument('--worker',action='store_true')
    parser.add_argument('--case')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.worker:
        asyncio.run(worker(args)); return
    assert args.phase=='after' or args.group=='known','Unseen cases run only after final edits'
    freeze=read(DATA/'freeze.json')
    assert all(sha(ROOT.parent/k)==v for k,v in freeze['protected_files'].items()),'Protected source changed'
    manifest_path=DATA/f'{args.phase}_{args.group}_manifest.json'
    assert not manifest_path.exists(),'Refuse overwrite or rerun'
    paths=[p for folder in [ROOT/'app',ROOT.parent/'frontend/src'] for p in folder.rglob('*') if p.is_file() and p.suffix in {'.py','.json','.md','.yaml','.tsx','.ts','.css'} and '__pycache__' not in str(p)]
    manifest={'phase':args.phase,'group':args.group,'files':{str(p.relative_to(ROOT.parent)).replace('\\','/'):sha(p) for p in paths},'runs':[]}
    if args.phase=='before':
        assert all(sha(DATA/'baseline'/k)==v for k,v in freeze['files'].items())
    manifest_path.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    for case in freeze[args.group+'_cases']:
        ledger=read(DATA/'budget.json')
        added=sum(v['attempts'] for k,v in ledger['by_run'].items() if k.startswith(('before_known_PK-','before_known_TM-','after_known_PK-','after_known_TM-','after_independent_')))
        existing=list(DATA.glob('*.log'))
        if len(existing)>=freeze['task_limit'] or ledger['attempts']>=ledger['request_limit'] or ledger['observed_tokens']+ledger['reserved_tokens']>=ledger['token_limit']:
            print('Budget/task cap reached; remaining cases not run.',flush=True); break
        prefix=DATA/f'{args.phase}_{args.group}_{case["case_id"]}'
        output=prefix.with_suffix('.json'); db=prefix.with_suffix('.sqlite3'); log=prefix.with_suffix('.log')
        assert not any(p.exists() for p in [output,db,log])
        key='independent' if args.group=='independent' else 'known_math' if case['case_id']=='TM-951' else 'known'
        source=(DATA/freeze['sources'][key]).resolve()
        assert sha(source)==freeze['source_hashes'][key]
        with sqlite3.connect(f'{source.as_uri()}?mode=ro',uri=True) as src, sqlite3.connect(db) as dst:
            src.backup(dst)
        env=dict(os.environ,PYTHONIOENCODING='utf-8',DATABASE_URL=f'sqlite+aiosqlite:///{db.as_posix()}',CHECKPOINTER_BACKEND='sqlite',MEMORY_EXTRACTION_ENABLED='false',EXPERIENCE_EXTRACTION_ENABLED='false',STUDENT_MEMORY_ENABLED='false')
        print(prefix.name+': started',flush=True)
        with log.open('x',encoding='utf-8') as stream:
            completed=subprocess.run([sys.executable,'-u',str(Path(__file__).resolve()),args.phase,'--worker','--group',args.group,'--case',case['case_id'],'--output',str(output)],cwd=ROOT,env=env,stdout=stream,stderr=subprocess.STDOUT)
        manifest['runs'].append({'case':case['case_id'],'output':output.name,'database':db.name,'exit_code':completed.returncode,'budget_interrupted':output.with_suffix('.budget_exhausted.json').exists()})
        manifest_path.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
        print(prefix.name+f': exited {completed.returncode}',flush=True)
        if completed.returncode or output.with_suffix('.budget_exhausted.json').exists():
            break

if __name__=='__main__':
    main()
