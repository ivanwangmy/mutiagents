"""Extract synthetic known-error evidence without model calls or credentials."""
import json
from pathlib import Path
import sqlite3
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app.agents.evidence_semantics import linear_observation_conflicts


def main():
    data=ROOT/'data/r6_eval'
    output=data/'round5_known_issue_reproduction_v2.json'
    assert not output.exists(),'Preserve prior reproduction'
    raw=json.loads((data/'round4_verified_2026-12-07_run1.json').read_text(encoding='utf-8'))
    tm=next(r for r in raw['results'] if r['case_id']=='TM-002')
    pk=next(r for r in raw['results'] if r['case_id']=='PK-002')
    original=json.loads((data/'round5_freeze.json').read_text(encoding='utf-8'))
    cases={c['case_id']:c for path in (ROOT/'evaluation/cases').glob('*.json')
        for c in json.loads(path.read_text(encoding='utf-8'))}
    source=data/'round3_temp_knowledge_2026-12-07.sqlite3'
    with sqlite3.connect(f'{source.as_uri()}?mode=ro',uri=True) as db:
        courses=db.execute('SELECT id,course_code,name FROM curriculum_courses ORDER BY id').fetchall()
        terms=db.execute('SELECT name,term FROM courses ORDER BY id').fetchall()
        versions=db.execute('SELECT version_code FROM curriculum_versions').fetchall()
    def quote(text,needle,after=160):
        i=text.find(needle)
        assert i>=0,needle
        return text[max(0,i-20):i+after]
    payload={'synthetic':True,'real_model_calls':0,
        'raw_file':'round4_verified_2026-12-07_run1.json',
        'issues':[
            {'name':'跨题共用函数与数据冲突','request':cases['TM-002']['user_input'],
             'answer_quote':quote(tm['actual_output'],'三题共用',330),
             'deterministic_conflicts':linear_observation_conflicts(tm['actual_output']),
             'correct_interpretation':'Independent source scenarios must not be merged; Q(12)=96 for Q=120-2P.',
             'earliest_visible_error':'Published Mia introduction; internal model cause unconfirmed.'},
            {'name':'实体ID冒充课程代码','answer_quote':quote(pk['actual_output'],'课程代码 r3tmp-cc-database'),
             'database_rows_id_code_name':courses,
             'correct_interpretation':'All actual course_code values are null; curriculum_course_id is an internal entity identifier.',
             'earliest_visible_error':'Mia first tool-based response, then Alex and final synthesis repeated it.'},
            {'name':'方向省略误读','answer_quote':quote(pk['actual_output'],'follow_ups 为空'),
             'code_reference':'app/tools/builtin/course_relation_query.py: direction=prerequisite sets follow_ups=[] and knowledge_relations=[].',
             'correct_interpretation':'follow_ups denotes successor courses and is excluded in prerequisite-only queries; empty does not imply no additional prerequisites.'},
            {'name':'学期与版本','course_terms':terms,'curriculum_versions':versions,
             'correct_interpretation':'Use term for teaching term, version_code for curriculum version; tool relation response does not expose every DB field.'},
            {'name':'初始知识点冒充课程','answer_quote':quote(pk['actual_output'],'先修课程有两条',190),
             'code_reference':'Original app/services/teaching_context.py render_for_agent labels KnowledgePoint prerequisites as 已审核先修知识.',
             'correct_interpretation':'Context contains knowledge-point relations, not curriculum prerequisite course records.'}],
        'freeze_sha_reference':original['source_sha256'],
        'limitations':'Extracted visible evidence, not a claim about hidden model reasoning; tool source availability is distinct from model adoption.'}
    for issue in payload['issues']:
        issue.setdefault('request',cases['PK-002']['user_input'])
    output.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Known issue evidence extracted; no real model calls.')


if __name__=='__main__':main()
