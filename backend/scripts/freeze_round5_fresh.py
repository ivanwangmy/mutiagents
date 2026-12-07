"""A fresh holdout after the first transfer set informed intent development."""
from pathlib import Path
import hashlib
import json
import shutil
import sqlite3

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/r6_eval'


def main():
    output=DATA/'round5_fresh_freeze.json'
    assert not output.exists()
    original=json.loads((DATA/'round5_freeze.json').read_text(encoding='utf-8'))
    cases=json.loads(json.dumps(original['holdout_cases']))
    for case in cases:
        case['course_profile']['course']='运输经济学' if case['case_id']=='TM-901' else '城市交通分析'
        case['tags']=['SYNTHETIC','round5_fresh_unseen']
        case['expected_answer_points']=[]
    cases[0].update(case_id='PK-903',user_input='请查城市交通分析的先修课程。用表格列出准确课程名、可用的正式课程代码和内部标识；缺失项保留缺失。最后分别说明开课学期和培养方案版本，若某项不在证据中就说未知。',
        expected_answer_points=['交通数据工程','交通统计','未提供'])
    cases[1].update(case_id='PK-904',user_input='只查询城市交通分析的先修课程方向。回答两个问题：这次空的后续关系字段是否足以判定没有后续课程？若课程代码没有返回，但先修表明确给出课程实体，是否仍能认定是课程？给出依据，勿扩大查询范围。',
        expected_answer_points=['交通数据工程','交通统计','不能','课程实体'])
    cases[2].update(case_id='TM-902',user_input='逐步核验这组现成练习：A为独立情境，价格P从5升到7，需求Q从80降到60，中点弹性答案6/7；B为另一情境，Q=180-4P，在P=15时点弹性答案0.5。请复算两个答案，并判断“二题同属Q=180-4P”能否成立。把A的两个点代入该函数核对；说明没有成本数据时能否认定利润最大。保留原始条件，不必生成其他练习。',
        expected_answer_points=['6/7','0.5','160','152','利润'])
    source=DATA/'round5_holdout_source.sqlite3'
    target=DATA/'round5_fresh_source.sqlite3'
    assert not target.exists()
    mapping=[('r5iso','r5fresh'),('环境监测数据分析','城市交通分析'),('监测数据管理','交通数据工程'),
        ('环境统计基础','交通统计'),('资源经济学','运输经济学'),
        ('SYNTHETIC-plan-Z9','SYNTHETIC-plan-K4'),('SYNTHETIC-term-2027S','SYNTHETIC-term-2028W')]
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
                        for a,b in mapping:new=new.replace(a,b)
                        if new!=value:changes[key]=new
                if changes:db.execute(f'UPDATE "{table}" SET '+','.join(f'"{k}"=?' for k in changes)+' WHERE rowid=?', [*changes.values(),row[0]])
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    # Freeze a self-contained original app for before-phase evaluation, without
    # swapping production files while current after-runs are in progress.
    runtime=DATA/'round5_baseline_runtime'
    assert not runtime.exists()
    shutil.copytree(ROOT/'app',runtime/'app',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for p in (DATA/'round5_original/app').rglob('*'):
        if p.is_file():
            q=runtime/'app'/p.relative_to(DATA/'round5_original/app')
            q.parent.mkdir(parents=True,exist_ok=True)
            q.write_bytes(p.read_bytes())
    # New module did not exist in the baseline and must not be imported there.
    new_module=runtime/'app/agents/evidence_semantics.py'
    if new_module.exists():new_module.unlink()
    assert all(hashlib.sha256((runtime/k).read_bytes()).hexdigest()==v
        for k,v in original['files'].items() if k.replace('\\','/').startswith('app/'))
    files={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (ROOT/'app').rglob('*') if p.is_file() and p.suffix in {'.py','.md','.yaml'}}
    output.write_text(json.dumps({'synthetic':True,'fresh_cases':cases,'replacements':mapping,
        'source_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'after_files':files,
        'policy':'No production changes after this freeze; all fresh before/after results retained.',
        'criteria':['课程名单准确','内部标识非课程代码','学期版本区分','方向省略不等于不存在','无代码仍可认定课程实体',
                    '6/7与0.5复算','160和152观测不相容','独立情境','收入非利润'],
        'development_disclosure':'First transfer set was used to discover negative generation intent, so is development regression, not unseen.'},ensure_ascii=False,indent=2),encoding='utf-8')
    print('Fresh holdout and original-app runtime frozen; no API calls.')


if __name__=='__main__':main()
