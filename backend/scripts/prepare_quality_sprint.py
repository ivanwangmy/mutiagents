"""Freeze a new development/independent experiment; never edit old fixtures."""
from pathlib import Path
import hashlib
import json
import shutil
import sqlite3
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/r6_eval/quality_sprint'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    DATA.mkdir(exist_ok=False)
    files = [p for folder in [ROOT/'app', ROOT/'evaluation', ROOT.parent/'frontend/src']
             for p in folder.rglob('*') if p.is_file() and p.suffix in {'.py','.json','.md','.yaml','.tsx','.ts','.css'} and '__pycache__' not in str(p)]
    snapshot = DATA/'baseline'
    for p in files:
        target = snapshot/p.relative_to(ROOT.parent)
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(p,target)
    # Independent synthetic fixture: different names, IDs, term and version.
    source=ROOT/'data/r6_eval/round5_fresh_source.sqlite3'
    target=DATA/'independent_source.sqlite3'
    mapping=[('r5fresh','qs-independent'),('城市交通分析','能源系统分析'),
             ('交通数据工程','能源数据管理'),('交通统计','应用统计基础'),
             ('运输经济学','能源经济学'),('SYNTHETIC-plan-K4','SYNTHETIC-plan-M8'),
             ('SYNTHETIC-term-2028W','SYNTHETIC-term-2029F')]
    with sqlite3.connect(f'{source.as_uri()}?mode=ro',uri=True) as src,sqlite3.connect(target) as dst:
        src.backup(dst)
    with sqlite3.connect(target) as db:
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            columns=[r[1] for r in db.execute(f'PRAGMA table_info("{table}")')]
            for row in db.execute(f'SELECT rowid,* FROM "{table}"').fetchall():
                changes={}
                for key,value in zip(columns,row[1:]):
                    if isinstance(value,str):
                        new=value
                        for old,replacement in mapping:new=new.replace(old,replacement)
                        if new!=value:changes[key]=new
                if changes:db.execute(f'UPDATE "{table}" SET '+','.join(f'"{k}"=?' for k in changes)+' WHERE rowid=?', [*changes.values(),row[0]])
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    old=json.loads((ROOT/'data/r6_eval/round5_fresh_freeze.json').read_text(encoding='utf-8'))['fresh_cases']
    cases=json.loads(json.dumps(old,ensure_ascii=False))
    for case in cases:
        case['tags']=['SYNTHETIC','quality_sprint_independent']
        case['course_profile']['course']='能源经济学' if case['case_id']=='TM-902' else '能源系统分析'
    cases[0].update(case_id='QS-I01',user_input='请查能源系统分析的先修课程。简洁列出课程名称、正式课程代码、内部标识；没有的字段保留未知。开课学期和培养方案版本分别是什么？',expected_answer_points=['能源数据管理','应用统计基础','未提供'])
    cases[1].update(case_id='QS-I02',user_input='只查能源系统分析的先修课程方向，简要说明：这次空的后续关系是否证明没有后续课程？无正式课程代码是否就不能认定课程实体？请依据返回证据回答，不增加其他方向查询。',expected_answer_points=['能源数据管理','应用统计基础','不能'])
    cases[2].update(case_id='QS-I03',user_input='核对已有练习即可，目前不必再生成额外的练习题。A为独立情境：P从6到10，Q从90降到70，中点法弹性答案0.5；B是另一情境：Q=200-5P，P=10时点弹性答案1/3。逐项复算，并把A两点代入B的函数，判断能否说两题共用该函数。没有成本资料能判断利润最大吗？',expected_answer_points=['0.5','1/3','170','150','利润'])
    original=[c for p in (ROOT/'evaluation/cases').glob('*.json') for c in json.loads(p.read_text(encoding='utf-8'))]
    protected={str(p.relative_to(ROOT.parent)).replace('\\','/'):sha(p) for p in files if '/model/' in p.as_posix() or '/evaluation/' in p.as_posix() or '/tools/' in p.as_posix() and p.name!='exercise_generate.py'}
    payload={'frozen_at':datetime.now(timezone.utc).isoformat(),'synthetic':True,
        'files':{str(p.relative_to(ROOT.parent)).replace('\\','/'):sha(p) for p in files},
        'protected_files':protected,'independent_cases':cases,
        'known_cases':[c for c in original if c['case_id'] in ['DS-009','PK-002','TM-002']],
        'sources':{'known':{'path':'round3_temp_knowledge_2026-12-07.sqlite3','sha256':sha(ROOT/'data/r6_eval/round3_temp_knowledge_2026-12-07.sqlite3')},'independent':{'path':'quality_sprint/independent_source.sqlite3','sha256':sha(target)}},
        'criteria':{'QS-I01':['两门课程名称正确','代码缺失不以内部ID代替','学期版本分开','核心产物完整'],
                    'QS-I02':['仅先修方向','省略不等于不存在','无代码仍是课程实体','不使用无效方向参数'],
                    'QS-I03':['不生成新题','0.5与1/3复算','170与150不等于90与70','独立情境','收入不等于利润']},
        'development_failures':'../round5_observed_failures.json; historical fifth-round failures are development data',
        'policy':'Inputs/context/criteria frozen before edits. Do not tune after independent results; retain every run.',
        'budget':{'requests':150,'tokens':1500000,'tasks':24}}
    (DATA/'freeze.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    (DATA/'budget.json').write_text(json.dumps({'request_limit':150,'token_limit':1500000,'attempts':0,'reserved_tokens':0,'observed_tokens':0,'unknown_usage_requests':0,'by_run':{}},indent=2),encoding='utf-8')
    print('Frozen baseline, independent inputs, synthetic source and new budget; zero API calls.')

if __name__=='__main__':main()
