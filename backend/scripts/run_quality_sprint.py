"""Run up to 24 frozen tasks in isolated SQLite copies; never overwrite outputs."""
from pathlib import Path
import argparse
import asyncio
import hashlib
import json
import os
import sqlite3
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/r6_eval/quality_sprint'
def read(p):return json.loads(p.read_text(encoding='utf-8'))

async def worker(args):
    sys.path.insert(0,str(ROOT))
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env',override=False)
    if args.phase=='before':sys.path.insert(0,str(DATA/'baseline/backend'))
    from openai._base_client import AsyncHttpxClientWrapper
    from urllib.parse import urlparse
    from app.core.config import settings
    from app.agents.registry import registry
    from app.memory.runtime import memory_runtime
    import evaluation.runner as runner
    from evaluation.schema import validate_case
    from quality_sprint_budget import ExperimentBudget,BudgetExhausted
    cases=read(DATA/'freeze.json')[args.group+'_cases']
    # Transport-only IDs: legacy Harness requires XX-NNN. Frozen inputs,
    # context/criteria remain byte-for-byte unchanged in freeze.json.
    aliases={'QS-I01':'PK-951','QS-I02':'PK-952','QS-I03':'TM-951'}
    cases=[{**c,'case_id':aliases.get(c['case_id'],c['case_id'])} for c in cases]
    for c in cases:assert not validate_case(c),validate_case(c)
    runner.load_all_cases=lambda:cases
    original=runner.run_case
    rows=[]
    async def save(*a,**kw):
        row=await original(*a,**kw)
        rows.append(row)
        args.output.with_suffix('.partial.json').write_text(json.dumps({'results':rows,'status':'partial','runtime':{
            'provider':settings.model_provider,'model':settings.model_name,'base_url':settings.model_base_url,
            'judge_prompt_version':'r6.3'}},ensure_ascii=False,indent=2),encoding='utf-8')
        return row
    runner.run_case=save
    send=AsyncHttpxClientWrapper.send
    budget=ExperimentBudget(DATA/'budget.json',args.output.name)
    AsyncHttpxClientWrapper.send=budget.wrap(send,urlparse(settings.model_base_url).hostname)
    registry.load()
    await memory_runtime.start()
    try:
        await runner.run_dataset(runner.RunOptions(mode='real',keep_data=True,output=args.output))
    except BudgetExhausted as exc:
        args.output.with_suffix('.budget_exhausted.json').write_text(json.dumps({'status':'budget_exhausted',
            'reason':str(exc),'quality_score':None,'completed_tasks':len(rows)},indent=2),encoding='utf-8')
        print('Experiment budget stopped; unfinished task has no quality score.',flush=True)
    finally:
        AsyncHttpxClientWrapper.send=send
        runner.run_case=original
        await memory_runtime.stop()

def main():
    p=argparse.ArgumentParser()
    p.add_argument('phase',choices=['before','after'])
    p.add_argument('--worker',action='store_true')
    p.add_argument('--group',choices=['known','independent'])
    p.add_argument('--output',type=Path)
    p.add_argument('--tag',default='')
    args=p.parse_args()
    if args.worker:asyncio.run(worker(args));return
    freeze=read(DATA/'freeze.json')
    assert all(ch.isalnum() or ch in '_-' for ch in args.tag)
    suffix='_'+args.tag if args.tag else ''
    manifest_path=DATA/(args.phase+suffix+'_manifest.json')
    assert not manifest_path.exists(),'Refuse overwrite'
    current={k:hashlib.sha256(((DATA/'baseline'/k) if args.phase=='before' else (ROOT.parent/k)).read_bytes()).hexdigest() for k in freeze['files']}
    if args.phase=='before':assert current==freeze['files'],'Frozen baseline changed'
    assert all(hashlib.sha256((ROOT.parent/k).read_bytes()).hexdigest()==v for k,v in freeze['protected_files'].items()),'Protected file changed'
    if args.phase=='after':
        for folder in [ROOT/'app',ROOT.parent/'frontend/src']:
            for path in folder.rglob('*'):
                if path.is_file() and path.suffix in {'.py','.tsx','.ts','.md','.yaml','.json','.css'} and '__pycache__' not in str(path):
                    current[str(path.relative_to(ROOT.parent)).replace('\\','/')]=hashlib.sha256(path.read_bytes()).hexdigest()
    manifest={'phase':args.phase,'files':current,'freeze_sha256':hashlib.sha256((DATA/'freeze.json').read_bytes()).hexdigest(),'runs':[]}
    manifest_path.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    for group in ([args.group] if args.group else ['known','independent']):
        source=ROOT/'data/r6_eval'/freeze['sources'][group]['path']
        assert hashlib.sha256(source.read_bytes()).hexdigest()==freeze['sources'][group]['sha256']
        for repeat in [1,2]:
            ledger=read(DATA/'budget.json')
            if ledger['attempts']>=150 or ledger['observed_tokens']+ledger['reserved_tokens']>=1500000:return
            prefix=DATA/f'{args.phase}_{group}{suffix}_{repeat}'
            output=prefix.with_suffix('.json');db=prefix.with_suffix('.sqlite3');log=prefix.with_suffix('.log')
            assert not any(p.exists() for p in [output,db,log])
            with sqlite3.connect(f'{source.as_uri()}?mode=ro',uri=True) as src,sqlite3.connect(db) as dst:src.backup(dst)
            env=dict(os.environ,PYTHONIOENCODING='utf-8',DATABASE_URL=f'sqlite+aiosqlite:///{db.as_posix()}',
                CHECKPOINTER_BACKEND='sqlite',MEMORY_EXTRACTION_ENABLED='false',EXPERIENCE_EXTRACTION_ENABLED='false',STUDENT_MEMORY_ENABLED='false')
            print(prefix.name+': started',flush=True)
            with log.open('x',encoding='utf-8') as stream:
                result=subprocess.run([sys.executable,'-u',str(Path(__file__).resolve()),args.phase,'--worker','--group',group,'--output',str(output)],cwd=ROOT,env=env,stdout=stream,stderr=subprocess.STDOUT)
            manifest['runs'].append({'group':group,'repeat':repeat,'output':output.name,'database':db.name,'exit_code':result.returncode})
            manifest_path.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
            print(prefix.name+f': exited {result.returncode}',flush=True)
            if result.returncode or output.with_suffix('.budget_exhausted.json').exists():return

if __name__=='__main__':main()
