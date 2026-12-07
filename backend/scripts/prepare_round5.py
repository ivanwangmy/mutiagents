"""Freeze round-5 development/holdout inputs before changing production code.

Only builds a new, explicitly synthetic SQLite copy; never edits round-3/4 data.
"""
from pathlib import Path
import hashlib
import json
import sqlite3
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/r6_eval'
OUT = DATA / 'round5_freeze.json'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    if OUT.exists():
        raise SystemExit('Freeze exists; refusing overwrite')
    source = DATA / 'round3_temp_knowledge_2026-12-07.sqlite3'
    target = DATA / 'round5_holdout_source.sqlite3'
    assert not target.exists()
    with sqlite3.connect(f'{source.as_uri()}?mode=ro', uri=True) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
    # These replacements define a separate synthetic fixture, not corrected
    # answers in the established fixture. Every text field, including evidence
    # and JSON, uses the same renaming map to retain referential consistency.
    replacements = [('r3tmp', 'r5iso'), ('商务数据分析', '环境监测数据分析'),
        ('数字经济数据库原理', '监测数据管理'), ('概率论与数理统计 B', '环境统计基础'),
        ('微观经济学', '资源经济学'), ('关系数据与SQL', '采样数据与查询'),
        ('随机变量与分布', '观测变量与分布'), ('SYNTHETIC-v1', 'SYNTHETIC-plan-Z9'),
        ('SYNTHETIC-2026', 'SYNTHETIC-term-2027S')]
    with sqlite3.connect(target) as db:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        for table in tables:
            columns = [r[1] for r in db.execute(f'PRAGMA table_info("{table}")')]
            for row in db.execute(f'SELECT rowid,* FROM "{table}"').fetchall():
                changes = {}
                for name, value in zip(columns, row[1:]):
                    if isinstance(value, str):
                        new = value
                        for old, replacement in replacements:
                            new = new.replace(old, replacement)
                        if new != value:
                            changes[name] = new
                if changes:
                    db.execute(f'UPDATE "{table}" SET '+','.join(f'"{k}"=?' for k in changes)+' WHERE rowid=?', [*changes.values(), row[0]])
        # Different relationship structure: business also has a real successor
        # inside this synthetic fixture; prerequisite-only queries hide it.
        relation = db.execute('SELECT * FROM curriculum_prerequisites LIMIT 1').fetchone()
        columns = [r[1] for r in db.execute('PRAGMA table_info(curriculum_prerequisites)')]
        relation = dict(zip(columns, relation))
        relation.update(id='r5iso-added-successor', curriculum_course_id='r5iso-cc-micro',
            prerequisite_course_id='r5iso-cc-business', evidence='SYNTHETIC 隔离迁移夹具：环境监测数据分析是资源经济学的先修课程。')
        db.execute('INSERT INTO curriculum_prerequisites ('+','.join(columns)+') VALUES ('+','.join('?' for _ in columns)+')', list(relation.values()))
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    original = [c for path in (ROOT/'evaluation/cases').glob('*.json') for c in json.loads(path.read_text(encoding='utf-8'))]
    def case(template, id, course, question, points):
        c = json.loads(json.dumps(next(c for c in original if c['case_id']==template)))
        c.update(case_id=id, user_input=question, source='derived', tags=['SYNTHETIC','round5_frozen_holdout'],
            expected_answer_points=points, expected_prerequisites=[], expected_knowledge_points=[])
        c['course_profile'] = {'course': course, 'chapter':'隔离迁移验证', 'knowledge_point':'证据与条件核验'}
        return c
    cases = [
        case('PK-002','PK-901','环境监测数据分析',
            '请核验环境监测数据分析的先修课程，准确列出课程名称，并区分课程代码与内部实体标识。说明哪些元数据实际可见，哪些没有提供；不要把学期当作培养方案版本。',
            ['监测数据管理','环境统计基础','内部实体标识','未提供']),
        case('PK-002','PK-902','环境监测数据分析',
            '查询环境监测数据分析的先修课程。请只按先修方向检索，并解释这次返回能否证明不存在后续课程；没有课程代码还能确认它是课程而不是知识点吗？',
            ['监测数据管理','环境统计基础','不能','后续课程']),
        case('TM-002','TM-901','资源经济学',
            '请核验下面两道练习及答案，暂不重新出题：题1是独立情境，P从8到10、Q从90到70，中点法弹性答案为1.125。题2是另一个情境，Q=150-3P，在P=20时点弹性答案为2/3。有人总结“它们共用Q=150-3P，第一题两个观测点都满足该式”。请复算每题，核验这句总结；另核验若题2改称同一函数在P=10时Q=70，是否相容。区分单题答案、跨题假设及收入与利润，不要只给总评。',
            ['1.125','2/3','120','独立情境','利润'])
    ]
    files = sorted(set(ROOT.glob('app/agents/**/*.*')) | set(ROOT.glob('app/model/*.py')) |
        set(ROOT.glob('app/tools/**/*.py')) | set(ROOT.glob('evaluation/**/*.py')) |
        set(ROOT.glob('evaluation/**/*.json')) | {ROOT/'app/services/teaching_context.py',ROOT/'app/services/knowledge_graph_service.py'})
    files = [p for p in files if p.suffix in {'.py','.md','.yaml','.json'} and '__pycache__' not in str(p)]
    snapshot = DATA/'round5_original'
    for p in files:
        q=snapshot/p.relative_to(ROOT)
        q.parent.mkdir(parents=True,exist_ok=True)
        q.write_bytes(p.read_bytes())
    payload = {'frozen_at':datetime.now(timezone.utc).isoformat(), 'synthetic':True,
        'budget':{'new_tasks':18,'max_api_attempts':120,'reserve_per_task':24},
        'source_sha256':sha(source),'holdout_source_sha256':sha(target),'replacements':replacements,
        'files':{str(p.relative_to(ROOT)):sha(p) for p in files},
        'known_cases':['DS-009','PK-002','TM-002'],'holdout_cases':cases,
        'manual_criteria': ['实际产物','实体ID不冒充代码','不混淆学期版本','不以省略字段断言无记录',
            '课程知识点区分','函数观测点相容','单题与跨题情境分开','保留纠错','权限及来源边界'],
        'boundary_mock_only':['无资料','权限不足','工具失败','只要提示','不要答案','普通解释'],
        'holdout_policy':'Frozen before production edits; after results no retuning on these cases.'}
    OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Frozen 3 holdout cases, new synthetic source, original code snapshots; no model calls.')


if __name__=='__main__':
    main()
