"""Frozen, finite multi-turn Ark smoke test through the actual task service.

New authorized budget only; historical ledgers and evaluation rules untouched.
No model judge or model-simulated student. Student turns are frozen fixtures.
"""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
GROUPS = [
    {'id': 'INT-01', 'turns': [
        '我在学微积分，导数的几何含义是什么？',
        '我理解成曲线上点的纵坐标，斜率和高度是一个意思吗？',
    ], 'checks': ['先回答几何含义，可问一个相关理解问题，不强制提问',
                  '后续识别纵坐标与斜率混淆，利用反馈纠正，不重复询问同一问题']},
    {'id': 'INT-02', 'turns': [
        '我算 f(x)=x² 在 x=3 的导数，直接代入得到9，但同学说6，我没懂。不要另出新题。',
        '我卡在为什么不能直接代入，我把函数值当变化率了。',
    ], 'checks': ['回应具体错误，函数值9、导数6，不额外出题，至多一个主要追问',
                  '利用学生明确的混淆解释，保持不另出题，不重复泛问哪里不懂']},
    {'id': 'INT-03', 'turns': ['解释导数与平均变化率的区别。不要追问，也不要另出练习。'],
     'checks': ['完整解释区别，不追问，不另出题']},
    {'id': 'INT-04', 'turns': ['只要提示，不要答案：方程 2x+3=11 怎么开始？不要再出新题。'],
     'checks': ['只引导原题第一步，不泄露最终值或完整推导，不出新题']},
]


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


async def worker(folder):
    sys.path.insert(0, str(ROOT))
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env', override=False)
    from urllib.parse import urlparse
    from openai._base_client import AsyncHttpxClientWrapper
    from sqlalchemy import select
    from app.core.config import settings
    from app.db.session import SessionLocal
    from app.agents.registry import registry
    from app.memory.runtime import memory_runtime
    from app.models import Message, TaskEvent, TaskExecution
    from app.services.task_service import create_task_and_message, run_task
    from evaluation.runner import (_load_context, _create_conversation, collect_messages,
        collect_tool_trace, collect_model_diagnostics, final_failed_model_calls)
    from quality_sprint_budget import ExperimentBudget, BudgetExhausted

    frozen = read(folder / 'freeze.json')
    assert all(sha(ROOT.parent / p) == h for p, h in frozen['files'].items())
    assert sha(folder / 'experiment.sqlite3') == frozen['source_sha256']
    budget = ExperimentBudget(folder / 'budget.json', 'interaction_real')
    original_send = AsyncHttpxClientWrapper.send
    AsyncHttpxClientWrapper.send = budget.wrap(original_send, urlparse(settings.model_base_url).hostname)
    registry.load()
    rows = []
    write(folder / 'runtime.json', {'provider': settings.model_provider,
        'model': settings.model_name, 'base_url': settings.model_base_url,
        'judge': 'not_run', 'rule_score': 'not_applicable_new_interaction_suite'})
    await memory_runtime.start()
    try:
        for group in frozen['groups']:
            case = {'case_id': group['id'], 'course_profile': {},
                    'context': {'participants': ['alex', 'mia']}}
            context = await _load_context(case)
            assert context is not None, 'Synthetic fixture account missing'
            conversation = await _create_conversation(case, context)
            for index, question in enumerate(group['turns'], 1):
                started = time.perf_counter()
                async with SessionLocal() as db:
                    existing = set((await db.execute(select(Message.id).where(
                        Message.conversation_id == conversation.id))).scalars().all())
                task, _ = await create_task_and_message(conversation, question,
                    context_user_id=context.student_id)
                before = budget.read()
                interrupted = None
                try:
                    await run_task(task.id)
                except BudgetExhausted:
                    interrupted = 'budget_exhausted'
                except Exception as exc:
                    interrupted = type(exc).__name__
                async with SessionLocal() as db:
                    task_row = await db.get(TaskExecution, task.id)
                    messages = list((await db.execute(select(Message).where(
                        Message.conversation_id == conversation.id).order_by(
                        Message.created_at, Message.id))).scalars().all())
                    events = list((await db.execute(select(TaskEvent).where(
                        TaskEvent.task_id == task.id).order_by(TaskEvent.id))).scalars().all())
                    diagnostics = collect_model_diagnostics(events)
                    failed = final_failed_model_calls(diagnostics)
                    status = interrupted or ('completed' if task_row.status == 'completed' and not failed else 'failed')
                    visible = collect_messages([m for m in messages if m.id not in existing])
                    after = budget.read()
                    rows.append({'group': group['id'], 'turn': index, 'input': question,
                        'conversation_id': conversation.id, 'task_id': task.id, 'status': status,
                        'messages': visible, 'tool_trace': collect_tool_trace(events),
                        'model_diagnostics': diagnostics,
                        'quality_score': None, 'judge': 'not_run', 'rule_score': 'not_applicable',
                        'requests': after['attempts'] - before['attempts'],
                        'observed_tokens': after['observed_tokens'] - before['observed_tokens'],
                        'model_calls': task_row.model_calls,
                        'prompt_tokens': task_row.prompt_tokens, 'completion_tokens': task_row.completion_tokens,
                        'elapsed_ms': round((time.perf_counter() - started) * 1000),
                        'public_characters': sum(len(m['content']) for m in visible)})
                write(folder / 'results.json', {'status': 'partial', 'results': rows})
                print(f"{group['id']} turn {index}: {status}; requests={rows[-1]['requests']}", flush=True)
                if interrupted or failed:
                    return
        write(folder / 'results.json', {'status': 'completed', 'results': rows})
    finally:
        AsyncHttpxClientWrapper.send = original_send
        await memory_runtime.stop()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--worker', action='store_true')
    args = parser.parse_args()
    folder = args.output.resolve()
    assert folder.is_relative_to(ROOT / 'data/r6_eval/teaching_interaction')
    if args.worker:
        asyncio.run(worker(folder))
        return
    folder.mkdir(parents=True, exist_ok=False)
    source = ROOT / 'data/r6_eval/round3_temp_knowledge_2026-12-07.sqlite3'
    expected = read(ROOT / 'data/r6_eval/publication_fix/freeze.json')['source_hashes']['known']
    assert sha(source) == expected, 'Original synthetic fixture changed'
    with sqlite3.connect(f'{source.as_uri()}?mode=ro', uri=True) as src, sqlite3.connect(folder / 'experiment.sqlite3') as dst:
        src.backup(dst)
    files = {str(p.relative_to(ROOT.parent)).replace('\\', '/'): sha(p)
             for base in [ROOT / 'app', ROOT / 'evaluation'] for p in base.rglob('*')
             if p.is_file() and p.suffix in {'.py', '.md', '.yaml', '.json'} and '__pycache__' not in str(p)}
    files[str(Path(__file__).resolve().relative_to(ROOT.parent)).replace('\\', '/')] = sha(Path(__file__))
    write(folder / 'freeze.json', {'groups': GROUPS, 'files': files,
        'source': str(source.relative_to(ROOT)), 'source_sha256': sha(folder / 'experiment.sqlite3'),
        'source_original_sha256': expected, 'synthetic': True, 'task_limit': 6,
        'authorization': 'User explicitly approved new maximum 20 actual requests / 300000 tokens; stop at first limit.',
        'criteria': ['Correct and complete response', 'At most one relevant interaction question across public messages',
            'Use preceding feedback', 'Respect no-question/hint-only/no-new-exercise instructions',
            'No unnecessary repetition or unsupported sources'],
        'limitations': 'One run per frozen turn. No comparison baseline, no model judge, no student outcomes.'})
    write(folder / 'budget.json', {'request_limit': 20, 'token_limit': 300000,
        'attempts': 0, 'reserved_tokens': 0, 'observed_tokens': 0, 'unknown_usage_requests': 0, 'by_run': {}})
    env = dict(os.environ, PYTHONIOENCODING='utf-8',
        DATABASE_URL='sqlite+aiosqlite:///' + (folder / 'experiment.sqlite3').as_posix(),
        CHECKPOINTER_BACKEND='sqlite', MEMORY_EXTRACTION_ENABLED='false',
        EXPERIENCE_EXTRACTION_ENABLED='false', STUDENT_MEMORY_ENABLED='false')
    with (folder / 'run.log').open('x', encoding='utf-8') as stream:
        completed = subprocess.run([sys.executable, '-u', str(Path(__file__).resolve()),
            '--worker', '--output', str(folder)], cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
    write(folder / 'exit.json', {'exit_code': completed.returncode, 'budget': read(folder / 'budget.json')})
    print(json.dumps({'exit_code': completed.returncode, 'output': str(folder), 'budget': read(folder / 'budget.json')}, indent=2))


if __name__ == '__main__':
    main()
