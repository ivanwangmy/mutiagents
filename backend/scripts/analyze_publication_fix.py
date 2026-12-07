"""Offline artifact and cost checks. Never changes scores or calls a model."""
from pathlib import Path
from collections import defaultdict
from fractions import Fraction
import json
import sqlite3

from analyze_quality_sprint import sha, material_hashes, primary

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/r6_eval/publication_fix'
DOCS=ROOT.parent/'docs'

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def main():
    freeze=read(DATA/'freeze.json')
    budget=read(DATA/'budget.json')
    carried=read(ROOT/'data/r6_eval/quality_sprint/budget.json')
    protected=all(sha(ROOT.parent/k)==v for k,v in freeze['protected_files'].items())
    assert protected
    after_manifests=[read(path) for path in DATA.glob('after_*_manifest.json')]
    assert after_manifests
    production_matches_real_candidate=all(sha(ROOT.parent/k)==v for manifest in after_manifests for k,v in manifest['files'].items())
    lines=['# 发布前核验修复：全部真实回答','',
           '合成资料、隔离 SQLite；全部原始评分保留。正文复核另列，不从分数推断正确。',
           'after 为首次候选版本。查看已知回归结果后追加了检查补丁；最终代码没有真实模型复跑，不能将本文件当作最终补丁的真实效果证明。','',
           '| 条件 | 组 | 用例 | 状态 | 规则分 | r6.3 | 请求 | token | 全部正文字符 | 最终正文字符 |',
           '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    details=[]; rows=[]; groups=defaultdict(list); runtimes=[]
    for phase,group in [('before','known'),('after','known'),('after','independent')]:
        cases=freeze[group+'_cases']
        for case in cases:
            path=DATA/f'{phase}_{group}_{case["case_id"]}.json'
            if not path.exists():
                lines.append(f'| {phase} | {group} | {case["case_id"]} | 未完成/未运行 | — | — | — | — | — | — |')
                continue
            data=read(path); runtimes.append(data['runtime'])
            source_key='independent' if group=='independent' else 'known_math' if case['case_id']=='TM-951' else 'known'
            source=(DATA/freeze['sources'][source_key]).resolve()
            assert sha(source)==freeze['source_hashes'][source_key]
            dbpath=path.with_suffix('.sqlite3')
            assert material_hashes(source)==material_hashes(dbpath),'Synthetic source rows changed'
            with sqlite3.connect(f'{dbpath.as_uri()}?mode=ro',uri=True) as db:
                for row in data['results']:
                    saved=db.execute('SELECT task_id,actual_output FROM evaluation_records WHERE id=?',(row['evaluation_id'],)).fetchone()
                    assert saved and saved[1]==row['actual_output']
                    task_id=saved[0]
                    events=[(name,json.loads(payload)) for name,payload in db.execute('SELECT event_type,payload FROM task_events WHERE task_id=?',(task_id,))]
                    tool_usage=[p for name,p in events if name=='material_generation_usage']
                    internal=sum(p.get('prompt_tokens',0)+p.get('completion_tokens',0) for p in tool_usage)
                    task_tokens=row['prompt_tokens']+row['completion_tokens']
                    judge_usage=(row.get('judge_result') or {}).get('usage') or {}
                    judge_tokens=sum(judge_usage.get(k,0) for k in ['prompt_tokens','completion_tokens'])
                    record_usage=budget['by_run'].get(path.name,{})
                    answer=primary(row['messages'])
                    tools=[{'name':name,'arguments':json.loads(args),'result':json.loads(result) if result else None,'status':status,'error':error,'duration_ms':duration}
                           for name,args,result,status,error,duration in db.execute('SELECT tool_name,arguments,result,status,error,duration_ms FROM tool_calls WHERE task_id=?',(task_id,))]
                    record={'phase':phase,'group':group,'case_id':row['case_id'],'task_id':task_id,'raw_file':path.name,
                        'status':row['status'],'stop_reason':row['stop_reason'],'rule_score':row['rule_total_score'],'judge_score':row['judge_score'],
                        'task_tokens':task_tokens,'task_prompt_tokens':row['prompt_tokens'],'task_completion_tokens':row['completion_tokens'],
                        'internal_generation_tokens':internal,'internal_generation_calls':len(tool_usage),'judge_tokens':judge_tokens,
                        'observed_tokens':record_usage.get('observed_tokens',0),'api_requests':record_usage.get('attempts',0),
                        'diagnostic_requests':len(row['model_diagnostics']),'unknown_usage_requests':record_usage.get('unknown_usage_requests',0),
                        'task_model_calls':row['model_calls'],'tool_calls':row['tool_calls'],
                        'repairs':sum(name=='delivery_repair_started' for name,_ in events),'latency_ms':row['latency_ms'],
                        'all_message_chars':sum(len(m['content']) for m in row['messages']),
                        'primary_chars':len(answer['content']) if answer else 0,'message_count':len(row['messages']),
                        'publication_failures':[p for name,p in events if name=='publication_check_failed'],
                        'tool_records':tools,'citation_audit':row['citation_audit'],'diagnostic_events':[(name,p) for name,p in events if name.startswith(('delivery_','publication_','synthesis_'))]}
                    record['usage_reconciled']=record['observed_tokens']==task_tokens+internal+judge_tokens
                    record['request_count_reconciled']=record['api_requests']==record['diagnostic_requests']
                    rows.append(record); groups[f'{phase}_{group}'].append(record)
                    lines.append(f'| {phase} | {group} | {row["case_id"]} | {row["status"]} | {row["rule_total_score"]} | {row["judge_score"]} | {record["api_requests"]} | {record["observed_tokens"]} | {record["all_message_chars"]} | {record["primary_chars"]} |')
                    details.extend([f'## {phase} / {group} / {row["case_id"]}','',f'用户请求：{case["user_input"]}','',
                        f'原始记录：[{path.name}](../backend/data/r6_eval/publication_fix/{path.name})；SQLite：[{dbpath.name}](../backend/data/r6_eval/publication_fix/{dbpath.name})；task_id `{task_id}`。','',
                        f'规则分 {row["rule_total_score"]}；r6.3 分 {row["judge_score"]}；运行状态 {row["status"]}；停止原因 {row["stop_reason"]}。',''])
                    for i,message in enumerate(row['messages'],1):
                        details.extend([f'### 发言 {i} / {message["agent_id"]} / {message["message_type"]}','',message['content'],''])
                    details.extend(['### 实际工具与核验记录','',
                        '工具正文受现有存储限长影响，不据此宣称逐字核验全部返回文本。完整合成资料副本和哈希另存。','',
                        '```json',json.dumps({'tool_records':tools,'knowledge_trace':row['knowledge_trace'],'citation_audit':row['citation_audit'],'events':record['diagnostic_events']},ensure_ascii=False,indent=2),'```',''])
    if runtimes:
        assert all(r==runtimes[0] for r in runtimes),'Runtime mismatch'
    fields=['task_tokens','task_prompt_tokens','task_completion_tokens','internal_generation_tokens','internal_generation_calls','judge_tokens','observed_tokens','api_requests','task_model_calls','tool_calls','repairs','latency_ms','all_message_chars','primary_chars','message_count']
    new_usage={k:budget[k]-carried[k] for k in ['attempts','observed_tokens','reserved_tokens','unknown_usage_requests']}
    interrupted=[{'file':path.name,**read(path)} for path in DATA.glob('*.budget_exhausted.json')]
    report={'synthetic':True,'protected_unchanged':protected,'protected_count':len(freeze['protected_files']),
        'production_matches_measured_candidate':production_matches_real_candidate,
        'final_candidate_real_validation':'not_run_after_development_followup',
        'independent_set_status':'frozen_not_executed_no_results_used_for_tuning',
        'runtime':runtimes[0] if runtimes else None,
        'new_usage':new_usage,'cumulative_budget':budget,'budget_interruptions':interrupted,'runs':rows,
        'groups':{group:{'tasks':len(values),**{field:sum(r[field] for r in values) for field in fields}} for group,values in groups.items()},
        'completed_task_usage':sum(r['observed_tokens'] for r in rows),
        'independent_arithmetic':{'arc_A':str(abs(Fraction(-24,4)*Fraction(6,84))),'point_B':str(Fraction(3*12,180-3*12)),
            'B_at_P4':180-3*4,'B_at_P8':180-3*8,'nonlinear_counterexample':'A(P)=120-6P+(P-4)(P-8) matches A points but is nonlinear'},
        'limitations':['One real run per condition; no stability claim','Independent set has no before condition due remaining budget','No teacher validation or real school knowledge coverage evidence','Publication guard is narrow and can miss unrecognized claims or overreject valid text']}
    assert budget['attempts']<=budget['request_limit'] and budget['observed_tokens']+budget['reserved_tokens']<=budget['token_limit']
    (DATA/'comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (DOCS/'AGENT_PUBLICATION_FIX_ALL_OUTPUTS.md').write_text('\n'.join(lines+['']+details),encoding='utf-8')
    print(json.dumps({'tasks':len(rows),'new_usage':new_usage,'groups':report['groups'],'interruptions':len(interrupted),'usage_reconciled':[r['usage_reconciled'] for r in rows]},ensure_ascii=True,indent=2))

if __name__=='__main__':
    main()
