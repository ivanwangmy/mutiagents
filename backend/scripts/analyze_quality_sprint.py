"""Offline immutable-record checks and separate metrics; no score changes."""
from pathlib import Path
import hashlib
import json
import sqlite3
from collections import defaultdict
from fractions import Fraction

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/r6_eval/quality_sprint'
DOCS=ROOT.parent/'docs'
TABLES=['courses','curriculum_versions','curriculum_courses','curriculum_prerequisites',
        'knowledge_sources','knowledge_chapters','knowledge_points','knowledge_links','knowledge_chunks']
def read(path):return json.loads(path.read_text(encoding='utf-8'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def material_hashes(path):
    with sqlite3.connect(f'{path.as_uri()}?mode=ro',uri=True) as db:
        return {table:hashlib.sha256(json.dumps(db.execute(f'SELECT * FROM {table} ORDER BY id').fetchall(),
            ensure_ascii=False,separators=(',',':')).encode()).hexdigest() for table in TABLES}
def primary(messages):
    if messages and messages[-1]['message_type']=='question':return messages[-1]
    return next((m for m in reversed(messages) if m['message_type']=='conclusion'),None) or next(
        (m for m in reversed(messages) if m['message_type'] in ['response','message']),None)

def main():
    freeze=read(DATA/'freeze.json'); after=read(DATA/'after_manifest.json')
    assert sha(DATA/'freeze.json')==after['freeze_sha256']
    unchanged=all(sha(ROOT.parent/k)==v for k,v in after['files'].items())
    assert unchanged,'Production changed after independent run freeze'
    protected=all(sha(ROOT.parent/k)==v for k,v in freeze['protected_files'].items())
    assert protected
    report={'protected_count':len(freeze['protected_files']),'protected_unchanged':protected,
        'production_unchanged_after_validation':unchanged,'budget':read(DATA/'budget.json'),
        'independent_aliases':{'QS-I01':'PK-951','QS-I02':'PK-952','QS-I03':'TM-951'},'runs':[],'groups':{}}
    lines=['# 专项优化：全部真实输出与原始评分','',
        '24 次任务，全部保留。原规则分、r6.3 分与正文复核互相独立。资料均为合成测试数据。',
        '独立题冻结编号 QS-I01/02/03 通过兼容映射传给 Harness：PK-951/PK-952/TM-951；仅编号变化，输入/上下文/标准未变。','',
        '| 条件 | 组 | 次数 | 用例 | 规则分 | r6.3分 | 状态 | 所有发言字符 | 整合答案字符 | 请求 |',
        '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    details=[];grouped=defaultdict(list);runtime=[]
    for phase in ['before','after']:
        for group in ['known','independent']:
            source=ROOT/'data/r6_eval'/freeze['sources'][group]['path']
            assert sha(source)==freeze['sources'][group]['sha256']
            for repeat in [1,2]:
                tag='_idcompat' if phase=='before' and group=='independent' else ''
                path=DATA/f'{phase}_{group}{tag}_{repeat}.json'
                data=read(path);runtime.append(data['runtime'])
                dbpath=path.with_suffix('.sqlite3')
                assert material_hashes(dbpath)==material_hashes(source)
                with sqlite3.connect(f'{dbpath.as_uri()}?mode=ro',uri=True) as db:
                    for row in data['results']:
                        saved=db.execute('SELECT task_id,actual_output FROM evaluation_records WHERE id=?',(row['evaluation_id'],)).fetchone()
                        assert saved and saved[1]==row['actual_output']
                        task_id=saved[0]
                        events=[(name,json.loads(body)) for name,body in db.execute('SELECT event_type,payload FROM task_events WHERE task_id=?',(task_id,))]
                        tool_usage=[p for name,p in events if name=='material_generation_usage']
                        repairs=[p for name,p in events if name=='delivery_repair_started']
                        internal=sum(p.get('prompt_tokens',0)+p.get('completion_tokens',0) for p in tool_usage)
                        task=row['prompt_tokens']+row['completion_tokens']
                        judge_usage=(row.get('judge_result') or {}).get('usage') or {}
                        judge=sum(judge_usage.get(k,0) for k in ['prompt_tokens','completion_tokens'])
                        tools=[{'tool':name,'arguments':json.loads(args),'result':json.loads(result) if result else None,
                            'status':status,'error':error,'duration_ms':duration} for name,args,result,status,error,duration in db.execute(
                                'SELECT tool_name,arguments,result,status,error,duration_ms FROM tool_calls WHERE task_id=?',(task_id,))]
                        answer=primary(row['messages'])
                        all_chars=sum(len(m['content']) for m in row['messages'])
                        answer_chars=len(answer['content']) if answer else None
                        record={'phase':phase,'group':group,'repeat':repeat,'case_id':row['case_id'],
                            'task_id':task_id,'source_file':path.name,'status':row['status'],'stop_reason':row['stop_reason'],
                            'rule_score':row['rule_total_score'],'judge_score':row['judge_score'],'judge_status':row['judge_status'],
                            'task_tokens':task,'task_prompt_tokens':row['prompt_tokens'],'task_completion_tokens':row['completion_tokens'],
                            'internal_generation_tokens':internal,'internal_generation_calls':len(tool_usage),'judge_tokens':judge,
                            'observed_tokens':task+internal+judge,'api_requests':len(row['model_diagnostics']),
                            'task_model_calls':row['model_calls'],'tool_calls':row['tool_calls'],'repairs':len(repairs),
                            'latency_ms':row['latency_ms'],'all_message_chars':all_chars,'primary_chars':answer_chars,
                            'message_count':len(row['messages']),'primary_type':answer['message_type'] if answer else None,
                            'tool_records':tools,'knowledge_trace':row['knowledge_trace'],'citation_audit':row['citation_audit'],
                            'events':[(name,payload) for name,payload in events if name.startswith(('delivery_','material_generation_','synthesis_'))]}
                        report['runs'].append(record);grouped[f'{phase}_{group}'].append(record)
                        lines.append(f"| {phase} | {group} | {repeat} | {row['case_id']} | {row['rule_total_score']} | {row['judge_score']} | {row['status']} | {all_chars} | {answer_chars} | {len(row['model_diagnostics'])} |")
                        key=f'{phase}-{group}-{repeat}-{row["case_id"]}'
                        case=next(c for c in freeze[group+'_cases'] if c['case_id']==row['case_id'] or report['independent_aliases'].get(c['case_id'])==row['case_id'])
                        details.extend([f'## {key}','',f'原始文件：[{path.name}](../backend/data/r6_eval/quality_sprint/{path.name})；task_id `{task_id}`。','',
                            f'用户请求：{case["user_input"]}','',f'原规则分：{row["rule_total_score"]}；r6.3分：{row["judge_score"]}；状态：{row["status"]}。',''])
                        for index,message in enumerate(row['messages'],1):
                            details.extend([f'### 发言 {index} / {message["agent_id"]} / {message["message_type"]}','',message['content'],''])
                        details.extend(['### 工具与引用诊断','',
                            '以下为现有 Harness 保存的标识与轨迹，部分工具正文未持久化，不能据此宣称已完整核验每段工具原文。','',
                            '```json',json.dumps({'tool_trace':row['tool_trace'],'knowledge_trace':row['knowledge_trace'],
                                'citation_audit':row['citation_audit'],'diagnostic_events':record['events']},ensure_ascii=False,indent=2),'```',''])
    assert all(r==runtime[0] for r in runtime),'Runtime configuration mismatch'
    report['runtime']=runtime[0]
    for group,rows in grouped.items():
        fields=['task_tokens','task_prompt_tokens','task_completion_tokens','internal_generation_tokens','internal_generation_calls',
            'judge_tokens','observed_tokens','api_requests','task_model_calls','tool_calls','repairs','latency_ms','all_message_chars','primary_chars','message_count']
        report['groups'][group]={'tasks':len(rows),**{key:sum(row[key] for row in rows) for key in fields}}
    assert len(report['runs'])==24
    assert sum(r['observed_tokens'] for r in report['runs'])==report['budget']['observed_tokens']
    assert sum(r['api_requests'] for r in report['runs'])==report['budget']['attempts']
    assert report['budget']['attempts']<=150 and report['budget']['observed_tokens']+report['budget']['reserved_tokens']<=1500000
    report['arithmetic']={'independent_A_arc':str(abs(Fraction(-20,4)*Fraction(8,80))),
        'independent_B_point':str(Fraction(5*10,150)),'function_at_6':200-5*6,'function_at_10':200-5*10,
        'known_arc':str(abs(Fraction(-20,2)*Fraction(11,90))),'known_point_at_25':str(Fraction(50,70)),
        'revenue_stationary_price':30,'revenue_second_derivative':-4}
    # Reproduce a newly observed guard defect without changing production after
    # looking at independent results. This does not count as a passing check.
    import sys
    sys.path.insert(0,str(ROOT))
    from app.agents.evidence_semantics import linear_observation_conflicts
    sample='第2题：需求函数Q=120-2P。P=20 时 Q=120-2×20=80。'
    report['new_guard_false_positive']={'input':sample,'expected_conflicts':[],
        'actual_conflicts':linear_observation_conflicts(sample),'status':'unresolved'}
    (DATA/'comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (DOCS/'AGENT_QUALITY_SPRINT_ALL_OUTPUTS.md').write_text('\n'.join(lines+['']+details),encoding='utf-8')
    print(json.dumps({'tasks':len(report['runs']),'budget':report['budget'],'groups':report['groups'],
        'protected_count':report['protected_count'],'false_positive':report['new_guard_false_positive']},ensure_ascii=False,indent=2))

if __name__=='__main__':main()
