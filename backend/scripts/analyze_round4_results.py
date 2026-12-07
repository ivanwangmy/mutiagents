"""Read-only evidence comparison. Does not change evaluator scores."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/r6_eval'
DOCS = ROOT.parent / 'docs'
TABLES = ['courses', 'curriculum_versions', 'curriculum_courses', 'curriculum_prerequisites',
          'knowledge_sources', 'knowledge_chapters', 'knowledge_points', 'knowledge_links', 'knowledge_chunks']


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def fingerprint(path):
    with sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True) as db:
        output = {}
        for table in TABLES:
            rows = db.execute(f'SELECT * FROM {table} ORDER BY id').fetchall()
            raw = json.dumps(rows, ensure_ascii=False, separators=(',', ':'))
            output[table] = {'count': len(rows), 'sha256': hashlib.sha256(raw.encode()).hexdigest()}
        return output


def readable(value):
    # Some preserved judge strings contain literal Unicode escapes. Display only;
    # the original JSON and raw scores remain unchanged.
    return re.sub(r'\\u([a-fA-F0-9]{4})', lambda m: chr(int(m[1], 16)), str(value))


def main():
    reference = fingerprint(DATA / 'round3_temp_knowledge_2026-12-07.sqlite3')
    manifests = {condition: read(DATA / f'round4_{condition}_2026-12-07_manifest.json')
                 for condition in ('before', 'after', 'refined', 'final', 'verified')}
    before_files = manifests['before']['files']
    protected = [p for p in before_files if p.startswith(('app/model/', 'evaluation/')) or
                 p.startswith('app/tools/') and p != 'app/tools/builtin/exercise_generate.py']
    protected_changes = {condition: [p for p in protected if manifests[condition]['files'].get(p) != before_files[p]]
                         for condition in ('after', 'refined', 'final', 'verified')}
    report = {'knowledge_reference': reference, 'protected_file_changes': protected_changes, 'runs': []}
    lines = ['# 第四轮全部真实运行与原始回答', '',
             '2026-12-07。before 为修改前；after、refined、final 为中间候选；verified 为最终验证版本。',
             '每个条件每题两次，全部保留。after 的失败不能从结果中删除。合成资料不证明真实教学效果。', '',
             '| 条件 | 次数 | 用例 | 状态 | 规则分 | r6.3分 | 任务调用/实际请求/评审请求 | 任务token 输入/输出 | 任务耗时秒 |',
             '| --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    detail = []
    for condition in ('before', 'after', 'refined', 'final', 'verified'):
        for repeat in (1, 2):
            path = DATA / f'round4_{condition}_2026-12-07_run{repeat}.json'
            result = read(path)
            dbpath = path.with_suffix('.sqlite3')
            material = fingerprint(dbpath)
            with sqlite3.connect(f'{dbpath.as_uri()}?mode=ro', uri=True) as db:
                for row in result['results']:
                    task = db.execute('SELECT task_id,actual_output,judge_scores FROM evaluation_records WHERE id=?',
                                      (row['evaluation_id'],)).fetchone()
                    assert task and task[1] == row['actual_output']
                    events = db.execute('SELECT event_type,payload FROM task_events WHERE task_id=? AND event_type IN (?,?,?)',
                                        (task[0], 'delivery_repair_started', 'delivery_incomplete', 'material_generation_usage')).fetchall()
                    attempts = row.get('model_diagnostics') or []
                    judge = [a for a in attempts if a.get('purpose') == 'judge']
                    entry = {k: row.get(k) for k in ['case_id', 'status', 'judge_score', 'rule_total_score',
                        'latency_ms', 'elapsed_seconds', 'model_calls', 'prompt_tokens', 'completion_tokens',
                        'tool_calls', 'failure_labels', 'operational_failure_reason']}
                    entry.update(condition=condition, repeat=repeat, task_id=task[0],
                        actual_api_attempts=len(attempts), judge_api_attempts=len(judge),
                        failed_attempts=sum(a.get('outcome') != 'success' for a in attempts),
                        delivery_events=[{'event': name, 'payload': json.loads(payload)} for name, payload in events],
                        materials_unchanged=material == reference, sqlite_output_matches=True,
                        runtime=result['runtime'], source_file=path.name)
                    generator_count = sum(t.get('name') == 'exercise_generate' for t in row.get('tool_trace') or [])
                    usage_events = [json.loads(p) for n, p in events if n == 'material_generation_usage']
                    entry['material_usage'] = usage_events
                    judge_usage = (row.get('judge_result') or {}).get('usage') or {}
                    tokens_known = (len(usage_events) == generator_count and
                        len(attempts) - len(judge) == row.get('model_calls', 0) + generator_count)
                    entry['total_tokens_complete'] = tokens_known
                    entry['observed_tokens_including_judge'] = (row.get('prompt_tokens', 0) + row.get('completion_tokens', 0)
                        + sum(u.get('prompt_tokens', 0) + u.get('completion_tokens', 0) for u in usage_events)
                        + judge_usage.get('prompt_tokens', 0) + judge_usage.get('completion_tokens', 0))
                    report['runs'].append(entry)
                    lines.append(f"| {condition} | {repeat} | {row['case_id']} | {row['status']} | {row.get('rule_total_score')} | {row.get('judge_score')} | {row.get('model_calls')}/{len(attempts)}/{len(judge)} | {row.get('prompt_tokens')}/{row.get('completion_tokens')} | {(row.get('latency_ms') or 0)/1000:.2f} |")
                    detail.extend(['', f"## {condition} / {repeat} / {row['case_id']}", '',
                        f"task_id：`{task[0]}`；结果：[JSON](../backend/data/r6_eval/{path.name})；[SQLite](../backend/data/r6_eval/{dbpath.name})。", '',
                        '### 回答正文（原样）', '', row['actual_output'], '',
                        '### 工具轨迹（不含查询正文）', '', '```json',
                        json.dumps(row.get('tool_trace'), ensure_ascii=False, indent=2), '```', '',
                        '### 模型评审（保留原分）', '',
                        readable((row.get('judge_result') or {}).get('summary')), '',
                        readable((row.get('judge_result') or {}).get('issues')), '',
                        '### 规则评测（保留原分）', '', '```json',
                        json.dumps(row.get('rule_report'), ensure_ascii=False, indent=2), '```', '',
                        '### 检索证据与引用诊断', '', '```json',
                        json.dumps({'knowledge_trace': row.get('knowledge_trace'), 'citation_audit': row.get('citation_audit')},
                                   ensure_ascii=False, indent=2), '```'])
    assert not any(protected_changes.values()), protected_changes
    assert all(r['materials_unchanged'] for r in report['runs']), 'Knowledge materials changed'
    assert len({json.dumps(r['runtime'], sort_keys=True) for r in report['runs']}) == 1, 'Runtime changed'
    report['token_accounting_limit'] = ('任务token不含工具内部出题及独立评审。verified 新增独立安全 usage 事件记录内部出题 token；'
        '历史工具内部usage被既有脱敏落库移除，无法恢复，故 total_tokens_complete=false 时是已知下限。'
        'refined 的预算收尾还会少计此前任务token，原值保留不改。实际API请求数使用调用诊断，包含内部出题和评审；此处非账单结算证明。')
    (DATA / 'round4_comparison.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    (DOCS / 'AGENT_ROUND4_ALL_OUTPUTS.md').write_text('\n'.join(lines + detail) + '\n', encoding='utf-8')
    for condition in ('before', 'after', 'refined', 'final', 'verified'):
        rows = [r for r in report['runs'] if r['condition'] == condition]
        print(condition, 'scores', [(r['case_id'], r['judge_score']) for r in rows],
              'requests', sum(r['actual_api_attempts'] for r in rows),
              'task_tokens', sum(r['prompt_tokens'] + r['completion_tokens'] for r in rows),
              'task_ms', sum(r['latency_ms'] for r in rows),
              'repairs', sum(e['event'] == 'delivery_repair_started' for r in rows for e in r['delivery_events']))


if __name__ == '__main__':
    main()
