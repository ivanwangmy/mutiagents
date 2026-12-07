"""Read-only comparison of raw experiment records; no evaluator modifications."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import sqlite3
from fractions import Fraction

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/r6_eval'
DOCS=ROOT.parent/'docs'
TABLES=['courses','curriculum_versions','curriculum_courses','curriculum_prerequisites',
        'knowledge_sources','knowledge_chapters','knowledge_points','knowledge_links','knowledge_chunks']


def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def materials(p):
    with sqlite3.connect(f'{p.as_uri()}?mode=ro',uri=True) as db:
        return {table:hashlib.sha256(json.dumps(db.execute(f'SELECT * FROM {table} ORDER BY id').fetchall(),
            ensure_ascii=False,separators=(',',':')).encode()).hexdigest() for table in TABLES}


def main():
    frozen=read(DATA/'round5_freeze.json')
    baseline=read(DATA/'round4_verified_2026-12-07_manifest.json')
    frozen['files']={k.replace('\\','/'):v for k,v in frozen['files'].items()}
    baseline['files']={k.replace('\\','/'):v for k,v in baseline['files'].items()}
    differences=[k for k,v in baseline['files'].items() if k in frozen['files'] and frozen['files'][k]!=v]
    assert not differences,differences
    known=DATA/'round3_temp_knowledge_2026-12-07.sqlite3'
    sources={'known':known,'development':DATA/'round5_holdout_source.sqlite3','fresh':DATA/'round5_fresh_source.sqlite3'}
    protected=[k for k in frozen['files'] if k.startswith(('app/model/','evaluation/')) or
        (k.startswith('app/tools/') and k!='app/tools/builtin/exercise_generate.py') or
        k=='app/services/knowledge_graph_service.py']
    changed_protected=[k for k in protected if sha(ROOT/k)!=frozen['files'][k]]
    assert not changed_protected,changed_protected
    fresh=read(DATA/'round5_fresh_freeze.json')
    assert all(sha(ROOT/k)==v for k,v in fresh['after_files'].items()),'Production changed after holdout freeze'
    assert sha(sources['known'])==frozen['source_sha256']
    assert sha(sources['development'])==frozen['holdout_source_sha256']
    assert sha(sources['fresh'])==fresh['source_sha256']
    report={'baseline_reused':True,'baseline_code_differences':differences,'protected_file_changes':changed_protected,
            'protected_file_count':len(protected),'fresh_after_code_unchanged':True,
            'budget':read(DATA/'round5_budget.json'),'runs':[],'incomplete_files':[],'interrupted_tasks':[]}
    assert report['budget']['attempts']<=report['budget']['limit']
    lines=['# 第 5 轮全部真实回答与原始评分','','known-before 复用第 4 轮 verified；development 是已用于开发的迁移组；fresh 是另行冻结、结果后未调参的独立验证组。',
        '原分完整保留，规则、模型评审与正文复核不可混合。原始资料均为合成测试资料。','',
        '| 分组 | 条件 | 次数 | 用例 | 状态 | 规则分 | r6.3 分 | 实际请求/评审 | 任务 token 输入/输出 | 耗时 ms |',
        '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    details=[]
    entries=[]
    for repeat in (1,2):
        entries.append((DATA/f'round4_verified_2026-12-07_run{repeat}.json','known','before',repeat))
    for phase,group in [('before','holdout'),('after','known'),('after','holdout'),('fresh-before','fresh'),('fresh-after','fresh')]:
        for repeat in (1,2):
            entries.append((DATA/f'round5_{phase}_{group}{"_configfix" if phase=="fresh-before" else ""}_run{repeat}.json',
                'development' if group=='holdout' else group,'before' if phase.endswith('before') else 'after',repeat))
    for path,group,phase,repeat in entries:
        partial=False
        if not path.exists():
            report['incomplete_files'].append(path.name)
            candidate=path.with_suffix('.partial.json')
            if not candidate.exists():continue
            data=read(candidate);partial=True
        else:data=read(path)
        dbpath=path.with_suffix('.sqlite3')
        assert materials(dbpath)==materials(sources[group]),path.name
        with sqlite3.connect(f'{dbpath.as_uri()}?mode=ro',uri=True) as db:
            for row in data['results']:
                saved=db.execute('SELECT task_id,actual_output FROM evaluation_records WHERE id=?',(row['evaluation_id'],)).fetchone()
                assert saved and saved[1]==row['actual_output'],path.name
                events=[(n,json.loads(p)) for n,p in db.execute('SELECT event_type,payload FROM task_events WHERE task_id=?',(saved[0],))]
                usage=[p for n,p in events if n=='material_generation_usage']
                attempts=row.get('model_diagnostics') or []
                judge=[a for a in attempts if a.get('purpose')=='judge']
                judge_usage=(row.get('judge_result') or {}).get('usage') or {}
                task_tokens=row.get('prompt_tokens',0)+row.get('completion_tokens',0)
                internal_tokens=sum(u.get('prompt_tokens',0)+u.get('completion_tokens',0) for u in usage)
                review_tokens=judge_usage.get('prompt_tokens',0)+judge_usage.get('completion_tokens',0)
                generations=sum(t.get('name')=='exercise_generate' for t in row.get('tool_trace') or [])
                rowdata={k:row.get(k) for k in ['case_id','status','judge_score','rule_total_score','model_calls','tool_calls',
                    'prompt_tokens','completion_tokens','latency_ms','operational_failure_reason','stop_reason']}
                rowdata.update(group=group,phase=phase,repeat=repeat,task_id=saved[0],source_file=path.name,partial=partial,
                    api_requests=len(attempts),judge_requests=len(judge),failed_attempts=sum(a.get('outcome')!='success' for a in attempts),
                    generator_tool_calls=generations,internal_generation_usage=usage,judge_usage=judge_usage,
                    observed_internal_generation_calls=len(usage),
                    task_tokens=task_tokens,internal_tokens=internal_tokens,judge_tokens=review_tokens,
                    observed_total_tokens=task_tokens+internal_tokens+review_tokens,
                    complete_token_accounting=(len(attempts)-len(judge)==row.get('model_calls',0)+len(usage)),
                    repairs=sum(n=='delivery_repair_started' for n,p in events),
                    incomplete_events=[p for n,p in events if n=='delivery_incomplete'],
                    materials_unchanged=True,sqlite_output_matches=True,runtime=data.get('runtime'))
                report['runs'].append(rowdata)
                lines.append(f"| {group} | {phase} | {repeat} | {row['case_id']} | {row['status']} | {row.get('rule_total_score')} | {row.get('judge_score')} | {len(attempts)}/{len(judge)} | {row.get('prompt_tokens')}/{row.get('completion_tokens')} | {row.get('latency_ms')} |")
                details.extend(['',f"## {group} / {phase} / {repeat} / {row['case_id']}",'',
                    f"task_id：`{saved[0]}`；[JSON](../backend/data/r6_eval/{path.name if not partial else path.with_suffix('.partial.json').name})；[SQLite](../backend/data/r6_eval/{dbpath.name})。",'',
                    '### 回答正文（原样）','',row['actual_output'],'','### 原始模型评审与规则报告','','```json',
                    json.dumps({'judge':row.get('judge_result'),'rules':row.get('rule_report')},ensure_ascii=False,indent=2),'```','',
                    '### 工具轨迹与来源诊断','','```json',json.dumps({k:row.get(k) for k in ['tool_trace','knowledge_trace','citation_audit']},ensure_ascii=False,indent=2),'```'])
    for marker in DATA.glob('round5_*.budget_exhausted.json'):
        prefix=marker.name.removesuffix('.budget_exhausted.json')
        dbpath=DATA/f'{prefix}.sqlite3'
        with sqlite3.connect(f'{sources["fresh"].as_uri()}?mode=ro',uri=True) as source_db:
            source_ids={r[0] for r in source_db.execute('SELECT id FROM task_executions')}
        with sqlite3.connect(f'{dbpath.as_uri()}?mode=ro',uri=True) as db:
            evaluated={r['task_id'] for r in report['runs']}
            for tid,status,conversation in db.execute('SELECT id,status,conversation_id FROM task_executions'):
                if tid in source_ids or tid in evaluated:continue
                events=[(n,json.loads(p)) for n,p in db.execute('SELECT event_type,payload FROM task_events WHERE task_id=?',(tid,))]
                attempts=[a for n,p in events if n=='model_call_diagnostics' for a in p.get('attempts',[])]
                messages=db.execute('SELECT sender_agent_id,content FROM messages WHERE conversation_id=? AND sender_agent_id IS NOT NULL ORDER BY created_at,id',(conversation,)).fetchall()
                output='\n\n'.join(f'【{a}】{b}' for a,b in messages)
                entry={'task_id':tid,'case_id':'TM-902','group':'fresh','phase':'after','repeat':2,
                    'cause':'experiment_budget_exhausted','stored_task_status':status,
                    'database':dbpath.name,'api_requests':len(attempts),'model_diagnostics':attempts,
                    'actual_output':output,'quality_score':None,'token_accounting_complete':False,
                    'internal_usage':[p for n,p in events if n=='material_generation_usage'],
                    'reason':'Process ended at external experiment quota. Stored running state is historical, not an active worker. No answer-quality score.'}
                report['interrupted_tasks'].append(entry)
                details.extend(['',f'## fresh / after / 2 / TM-902：预算中止，未评分','',
                    f'任务 `{tid}`；[中止记录](../backend/data/r6_eval/{marker.name})；[SQLite](../backend/data/r6_eval/{dbpath.name})。',
                    '任务未公开 Agent 回答；不生成空回答质量分。数据库保留中止时的 running 状态，当前进程已退出。','',
                    '```json',json.dumps(entry,ensure_ascii=False,indent=2),'```'])
    report['new_completed_requests']=sum(r['api_requests'] for r in report['runs'] if not(r['group']=='known' and r['phase']=='before'))
    report['interrupted_requests']=sum(r['api_requests'] for r in report['interrupted_tasks'])
    assert report['new_completed_requests']+report['interrupted_requests']==report['budget']['attempts']
    # Independent exact arithmetic; labels explicitly say computed references,
    # not model performance or evaluator replacement.
    report['deterministic_reference']={
        'round4_tm_inconsistent_common_function':{'Q_at_P12':120-2*12,'claimed_Q':80},
        'development_arc':str(abs(Fraction(-20,80)/Fraction(2,9))),
        'development_point':str(Fraction(3*20,150-3*20)),
        'development_Q_at_8_10':[150-3*8,150-3*10],
        'fresh_arc':str(abs(Fraction(-20,70)/Fraction(2,6))),
        'fresh_point':str(Fraction(4*15,180-4*15)),
        'fresh_Q_at_5_7':[180-4*5,180-4*7],
        'binomial_variance_relation':'For n>0 and 0<p<1: Var/E=1-p<1; p>0.5 does not reverse this.',
        'revenue_change_at_30_for_Q120_2P':'R(30+h)-R(30)=-2*h^2; zero derivative is not exact unchanged revenue.'}
    (DATA/'round5_comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (DOCS/'AGENT_ROUND5_ALL_OUTPUTS.md').write_text('\n'.join(lines+details)+'\n',encoding='utf-8')
    for group in ['known','development','fresh']:
        for phase in ['before','after']:
            rows=[r for r in report['runs'] if r['group']==group and r['phase']==phase]
            print(group,phase,[(r['case_id'],r['repeat'],r['judge_score']) for r in rows],
                'requests',sum(r['api_requests'] for r in rows),'task_tokens',sum(r['task_tokens'] for r in rows),
                'latency',sum(r['latency_ms'] or 0 for r in rows))


if __name__=='__main__':main()
