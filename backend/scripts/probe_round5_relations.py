"""No-model reproduction of actual relation tool payloads on a new SQLite copy."""
from pathlib import Path
import asyncio
import json
import os
import sqlite3
import sys

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/r6_eval'
TARGET=DATA/'round5_tool_probe.sqlite3'
OUTPUT=DATA/'round5_tool_probe.json'


async def main():
    assert not TARGET.exists() and not OUTPUT.exists()
    source=DATA/'round5_fresh_source.sqlite3'
    with sqlite3.connect(f'{source.as_uri()}?mode=ro',uri=True) as src,sqlite3.connect(TARGET) as dst:
        src.backup(dst)
    os.environ['DATABASE_URL']='sqlite+aiosqlite:///'+TARGET.as_posix()
    os.environ['STUDENT_MEMORY_ENABLED']='false'
    sys.path.insert(0,str(ROOT))
    from app.core.agent_context import AgentToolRuntime,agent_tool_runtime
    from app.tools.builtin.course_relation_query import _handler
    from app.model.diagnostics import capture_model_calls
    from app.db.session import engine
    with sqlite3.connect(TARGET) as db:
        cid=db.execute('SELECT id FROM conversations WHERE course_id=? LIMIT 1',('r5fresh-course-business',)).fetchone()[0]
    token=agent_tool_runtime.set(AgentToolRuntime(conversation_id=cid,agent_id='mia'))
    try:
        with capture_model_calls() as calls:
            results=[]
            for args in [{'direction':'prerequisite'},{'direction':'successor'},
                         {'direction':'prerequisite','course_id':'SYNTHETIC-term-2028W'}]:
                response=await _handler(args)
                response.pop('caller',None)
                results.append({'arguments':args,'actual_tool_return':response})
        assert not calls
        assert results[0]['actual_tool_return']['follow_ups']==[]
        assert results[1]['actual_tool_return']['follow_ups'][0]['name']=='运输经济学'
        assert results[2]['actual_tool_return']['reason']=='course_not_found'
        OUTPUT.write_text(json.dumps({'synthetic':True,'real_model_calls':0,'results':results},ensure_ascii=False,indent=2),encoding='utf-8')
        print('3 actual relation-tool probes; zero model calls; raw safe payloads saved.')
    finally:
        agent_tool_runtime.reset(token)
        await engine.dispose()


if __name__=='__main__':asyncio.run(main())
