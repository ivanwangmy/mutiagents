"""Offline evidence export. Does not rescore, modify production or call models."""
import argparse
import hashlib
import json
from pathlib import Path
from fractions import Fraction

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    folder = args.folder.resolve()
    assert folder.is_relative_to(ROOT / 'data/r6_eval/teaching_interaction')
    load = lambda name: json.loads((folder / name).read_text(encoding='utf-8'))
    freeze, result, budget = load('freeze.json'), load('results.json'), load('budget.json')
    rows = result['results']
    unchanged = all(hashlib.sha256((ROOT.parent / path).read_bytes()).hexdigest() == digest
                    for path, digest in freeze['files'].items())
    # Pure arithmetic only: correct values do not validate all prose claims.
    h = Fraction(1, 1000)
    delta = (3 + h)**2 - 9
    checks = {'f_at_3': 3**2, 'derivative_at_3': 2*3,
              'delta_exact': str(delta), 'difference_quotient_exact': str(delta/h),
              'invertibility_does_not_imply_identity': {'b': 3, 'a_equals_2b': 6}}
    assert checks['f_at_3'] == 9 and checks['derivative_at_3'] == 6
    assert delta/h == Fraction(6001, 1000)
    completed = [(r['group'], r['turn']) for r in rows if r['status'] == 'completed']
    observed = {(r['group'], r['turn']) for r in rows}
    not_started = [{'group': g['id'], 'turn': i} for g in freeze['groups']
                   for i in range(1, len(g['turns'])+1) if (g['id'], i) not in observed]
    summary = {'status': 'budget_stopped' if any(r['status']=='budget_exhausted' for r in rows) else result['status'],
        'planned_tasks': freeze['task_limit'], 'completed_tasks': len(completed),
        'interrupted_tasks': len(rows)-len(completed), 'not_started': not_started,
        'actual_api_requests': budget['attempts'], 'observed_tokens': budget['observed_tokens'],
        'reserved_tokens': budget['reserved_tokens'], 'unknown_usage_requests': budget['unknown_usage_requests'],
        'elapsed_ms_sum_including_interrupted': sum(r['elapsed_ms'] for r in rows),
        'public_characters_including_interrupted': sum(r['public_characters'] for r in rows),
        'frozen_files_unchanged': unchanged, 'deterministic_checks': checks,
        'task_request_sum_matches_budget': sum(r['requests'] for r in rows)==budget['attempts'],
        'task_token_sum_matches_budget': sum(r['observed_tokens'] for r in rows)==budget['observed_tokens'],
        'original_fixture_unchanged': hashlib.sha256((ROOT / freeze['source']).read_bytes()).hexdigest()==freeze['source_original_sha256'],
        'quality_verdict': 'not_passed; see visible review; no numerical score',
        'rule_score': 'not_applicable_new_interaction_suite', 'r6_3_judge': 'not_run'}
    assert unchanged and summary['original_fixture_unchanged']
    assert summary['task_request_sum_matches_budget'] and summary['task_token_sum_matches_budget']
    # Scan output artifacts for exact configured secrets without printing values.
    from dotenv import dotenv_values
    secrets = [str(v) for k,v in dotenv_values(ROOT/'.env').items()
               if v and len(str(v))>=12 and any(t in k.upper() for t in ('KEY','TOKEN','PASSWORD','SECRET'))]
    scan_paths = [p for p in folder.iterdir() if p.suffix in {'.json','.log'}]
    matches = [p.name for p in scan_paths if any(s in p.read_text(encoding='utf-8') for s in secrets)]
    summary['configured_secret_scan_matches'] = matches
    assert not matches, 'Sensitive value detected; redact before report'
    (folder/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    lines = ['# 教学互动真实运行全部公开回答', '',
             '本次只运行修改后版本；不构成前后改进幅度证明。保留所有已公开发言，包括中断任务的部分回答。', '']
    for row in rows:
        lines += [f"## {row['group']} 第 {row['turn']} 轮：{row['status']}", '',
                  '用户：'+row['input'], '',
                  f"实际请求 {row['requests']}；观测 token {row['observed_tokens']}；耗时 {row['elapsed_ms']} ms；公开字符 {row['public_characters']}。", '']
        for m in row['messages']:
            lines += [f"### {m['agent_id']} / {m['message_type']}", '', m['content'], '']
    lines += ['## 未启动任务', '', json.dumps(not_started,ensure_ascii=False), '']
    (ROOT.parent/'docs/TEACHING_INTERACTION_REAL_OUTPUTS.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
