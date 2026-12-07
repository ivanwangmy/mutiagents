"""Offline replay of recorded failures plus artifact integrity; no paid calls."""
from pathlib import Path
import hashlib
import importlib.util
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/r6_eval/publication_fix'
sys.path.insert(0,str(ROOT))
from app.agents.evidence_semantics import linear_observation_conflicts, reasoning_gaps, course_claim_gaps
from app.agents.learning_delivery import exercise_blocks, delivery_gaps

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    freeze=read(DATA/'freeze.json')
    old_module=DATA/'baseline/backend/app/agents/evidence_semantics.py'
    spec=importlib.util.spec_from_file_location('publication_baseline_semantics',old_module)
    old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
    sample='第2题：需求函数Q=120-2P。P=20 时 Q=120-2×20=80。'
    previous=read(ROOT/'data/r6_eval/quality_sprint/after_known_2.json')
    missing=next(r for r in previous['results'] if r['case_id']=='TM-002')
    target=next((m['content'] for m in reversed(missing['messages']) if m['message_type']=='conclusion'),missing['messages'][-1]['content'])
    math=read(DATA/'after_known_TM-951.json')['results'][0]
    math_question=next(c['user_input'] for c in freeze['known_cases'] if c['case_id']=='TM-951')
    replay={'arithmetic_false_positive':{'input':sample,'baseline':old.linear_observation_conflicts(sample),'final_candidate':linear_observation_conflicts(sample)},
        'historical_missing_third':{'source':'quality_sprint/after_known_2.json / TM-002','valid_stem_count':len(exercise_blocks(target)),
            'gaps':delivery_gaps('请生成三道练习并给答案',target,[])},
        'early_course':{'source':'quality_sprint/unresolved_failures.json / QS-EARLY-COURSE-ASSERTION',
            'gaps':course_claim_gaps('查询先修课程','商务数据分析的先修课程有两门：**关系数据与SQL**、**随机变量与分布**',[])},
        'recorded_candidate1_math':[{'agent':m['agent_id'],'type':m['message_type'],'gaps':reasoning_gaps(math_question,m['content'])} for m in math['messages']],
        'scope':'Offline replay of development failures, not new independent validation or proof of final real-model behavior'}
    (DATA/'offline_replay.json').write_text(json.dumps(replay,ensure_ascii=False,indent=2),encoding='utf-8')
    paths=[p for folder in [ROOT/'app',ROOT.parent/'frontend/src'] for p in folder.rglob('*') if p.is_file() and p.suffix in {'.py','.json','.md','.yaml','.tsx','.ts','.css'} and '__pycache__' not in str(p)]
    assert replay['historical_missing_third']['valid_stem_count']==2
    manifest={'candidate':'final_after_historical_stem_replay','files':{str(p.relative_to(ROOT.parent)).replace('\\','/'):sha(p) for p in paths},
              'freeze_sha256':sha(DATA/'freeze.json'),'protected_unchanged':all(sha(ROOT.parent/k)==v for k,v in freeze['protected_files'].items()),
              'mock_test_record':'regression_candidate3.xml','real_model_validation':'not_run','independent_validation':'not_run_budget_reservation_stopped_before_send',
              'independent_case_results_seen':False}
    final_manifest=DATA/'final_candidate3_manifest.json'
    if final_manifest.exists():
        assert read(final_manifest)==manifest,'Refuse to replace final frozen candidate'
    else:
        final_manifest.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    from dotenv import dotenv_values
    config=dotenv_values(ROOT/'.env')
    secret_values=[v.encode() for k,v in config.items() if v and len(v)>12 and k in {'ARK_API_KEY','DEEPSEEK_API_KEY','OPENAI_API_KEY','SECRET_KEY','JWT_SECRET_KEY'}]
    leaks=[]
    for path in DATA.rglob('*'):
        if path.is_file() and path.suffix in {'.json','.log','.md','.txt','.xml','.sqlite3'}:
            raw=path.read_bytes()
            if any(value in raw for value in secret_values):
                leaks.append(str(path.relative_to(DATA)))
    integrity={'protected_unchanged':manifest['protected_unchanged'],'independent_fixture_unchanged':sha(DATA/'independent_source.sqlite3')==freeze['source_hashes']['independent'],
               'secret_scan_files_with_match':leaks,'final_manifest_sha256':sha(final_manifest),
               'offline_replay_sha256':sha(DATA/'offline_replay.json'),'final_test_xml_sha256':sha(DATA/'regression_candidate3.xml')}
    assert not leaks and integrity['protected_unchanged'] and integrity['independent_fixture_unchanged']
    (DATA/'integrity.json').write_text(json.dumps(integrity,indent=2),encoding='utf-8')
    print(json.dumps({'integrity':integrity,'recorded_math_messages_now_flagged':[bool(r['gaps']) for r in replay['recorded_candidate1_math']],
                      'missing_stem_count':replay['historical_missing_third']['valid_stem_count']},ensure_ascii=True,indent=2))

if __name__=='__main__':
    main()
