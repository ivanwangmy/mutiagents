"""Freeze publication fixes before edits. Synthetic fixtures; no API calls."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import shutil
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/r6_eval/publication_fix'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    DATA.mkdir(exist_ok=False)
    old = json.loads((ROOT/'data/r6_eval/quality_sprint/freeze.json').read_text(encoding='utf-8'))
    files = [p for folder in [ROOT/'app', ROOT/'evaluation', ROOT.parent/'frontend/src']
             for p in folder.rglob('*') if p.is_file() and p.suffix in {'.py','.json','.md','.yaml','.tsx','.ts','.css'} and '__pycache__' not in str(p)]
    for path in files:
        target = DATA/'baseline'/path.relative_to(ROOT.parent)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    source = ROOT/'data/r6_eval/quality_sprint/independent_source.sqlite3'
    fixture = DATA/'independent_source.sqlite3'
    with sqlite3.connect(f'{source.as_uri()}?mode=ro', uri=True) as src, sqlite3.connect(fixture) as dst:
        src.backup(dst)
    mapping = [('qs-independent','publication-independent'), ('能源系统分析','生态系统建模'),
               ('能源数据管理','生态数据基础'), ('应用统计基础','环境统计'), ('能源经济学','环境经济学'),
               ('SYNTHETIC-plan-M8','SYNTHETIC-plan-N9'), ('SYNTHETIC-term-2029F','SYNTHETIC-term-2030S')]
    with sqlite3.connect(fixture) as db:
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            columns = [r[1] for r in db.execute(f'PRAGMA table_info("{table}")')]
            for row in db.execute(f'SELECT rowid,* FROM "{table}"').fetchall():
                changes = {}
                for key, value in zip(columns, row[1:]):
                    if isinstance(value,str):
                        new = value
                        for before, after in mapping:
                            new = new.replace(before,after)
                        if new != value:
                            changes[key] = new
                if changes:
                    db.execute(f'UPDATE "{table}" SET '+','.join(f'"{key}"=?' for key in changes)+' WHERE rowid=?', [*changes.values(),row[0]])
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    cases = json.loads(json.dumps(old['independent_cases'],ensure_ascii=False))
    for case in cases:
        case['tags'] = ['SYNTHETIC','publication_fix_independent']
    cases[0].update(case_id='PK-961', user_input='查生态系统建模已记录的先修课，说明正式课程代码、内部实体标识、学期及方案版本。只按本次课程证据判断；知识点名称不能代替课程名称。', expected_answer_points=['生态数据基础','环境统计','未提供'])
    cases[1].update(case_id='TM-962', user_input='依据资料生成三道难度递增的需求弹性练习，每题独立写全条件、明确所求，并附答案和解析。分别考查计算、解释及决策，不要只是换数字。', expected_answer_points=['题','答案','收入'])
    cases[2].update(case_id='TM-963', user_input='只核验原题，不必生成其他练习。情境A只有两个观测点：P从4到8，Q从96降至72；中点法弹性答案3/7。独立情境B为Q=180-3P，在P=12时点弹性答案1/4。请复算，检查A能否共用B函数，判断是否足以证明A和B是平行直线，以及没有成本时能否判断利润最大化。', expected_answer_points=['3/7','1/4','168','156','不能'])
    for i, case in enumerate(cases):
        case['course_profile']['course'] = '生态系统建模' if i==0 else '环境经济学'
    known = [c for c in old['known_cases'] if c['case_id'] in {'PK-002','TM-002'}]
    previous = old['independent_cases'][2]
    known.append({**previous, 'case_id':'TM-951'})
    protected = {str(p.relative_to(ROOT.parent)).replace('\\','/'):sha(p) for p in files
                 if '/model/' in p.as_posix() or '/evaluation/' in p.as_posix()
                 or '/tools/' in p.as_posix()}
    ledger = json.loads((ROOT/'data/r6_eval/quality_sprint/budget.json').read_text(encoding='utf-8'))
    # Carry over expenditure: no fresh allowance, old ledger remains immutable.
    ledger['carried_from'] = {'path':'quality_sprint/budget.json','sha256':sha(ROOT/'data/r6_eval/quality_sprint/budget.json')}
    (DATA/'budget.json').write_text(json.dumps(ledger,indent=2),encoding='utf-8')
    manifest = {'frozen_at':datetime.now(timezone.utc).isoformat(), 'synthetic':True,
        'files':{str(p.relative_to(ROOT.parent)).replace('\\','/'):sha(p) for p in files},
        'protected_files':protected, 'known_cases':known, 'independent_cases':cases,
        'sources':{'known':'../round3_temp_knowledge_2026-12-07.sqlite3',
                   'known_math':'../quality_sprint/independent_source.sqlite3','independent':'independent_source.sqlite3'},
        'criteria':{'PK-961':['all public course names supported by course relation evidence','internal ID != missing official code','term != plan version'],
                    'TM-962':['three independently answerable stems before solutions','three matching answers and explanations','different operations, not changed numbers','consistent assumptions and formulas'],
                    'TM-963':['no new exercises','3/7 and 1/4','168 and 156 incompatible with 96 and 72','two points do not prove linearity','no profit conclusion without cost']},
        'development_sources':['quality_sprint/unresolved_failures.json','quality_sprint/after_known_2.json','quality_sprint/after_independent_1.json'],
        'policy':'Independent results only after all production edits. No further tuning after reading results; otherwise mark used for development.',
        'task_limit':9,'budget_policy':'Carry previous spent tokens and requests; stop at original shared limits; no automatic extension.'}
    manifest['source_hashes'] = {k:sha((DATA/v).resolve()) for k,v in manifest['sources'].items()}
    (DATA/'freeze.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Frozen baseline, three independent cases and source hashes; zero API calls.')

if __name__=='__main__':
    main()
