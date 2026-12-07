"""Prove the experiment quota gates SDK HTTP requests without network traffic."""
import asyncio
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest


@pytest.mark.parametrize('limit',[0,1])
def test_sdk_quota_counts_and_stops_before_extra_send(monkeypatch,tmp_path,limit):
    script=Path(__file__).resolve().parents[1]/'scripts/run_round5_controlled.py'
    spec=importlib.util.spec_from_file_location('round5_driver_test',script)
    driver=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    import evaluation.runner as runner
    from evaluation.loader import load_all_cases
    from app.agents.registry import registry
    from app.memory.runtime import memory_runtime
    from app.core.config import settings
    from openai._base_client import AsyncHttpxClientWrapper
    from urllib.parse import urlparse

    freeze=tmp_path/'freeze.json'
    freeze.write_text(json.dumps({'holdout_cases':[load_all_cases()[0]]}),encoding='utf-8')
    ledger=tmp_path/'ledger.json'
    ledger.write_text(json.dumps({'attempts':0,'limit':limit,'by_run':{}}),encoding='utf-8')
    monkeypatch.setattr(driver,'FREEZE',freeze)
    monkeypatch.setattr(driver,'LEDGER',ledger)
    monkeypatch.setattr(registry,'load',lambda:None)
    async def noop():pass
    monkeypatch.setattr(memory_runtime,'start',noop)
    monkeypatch.setattr(memory_runtime,'stop',noop)
    monkeypatch.setenv('DATABASE_URL','sqlite+aiosqlite:///isolated-synthetic')
    transport_calls=[]
    async def handler(request):
        transport_calls.append(request)
        return httpx2.Response(200,json={'synthetic':True})
    async def fake_dataset(options):
        host=urlparse(settings.model_base_url).hostname
        async with AsyncHttpxClientWrapper(transport=httpx2.MockTransport(handler)) as client:
            for _ in range(2):
                await client.post(f'https://{host}/synthetic-quota-test',json={'synthetic':True})
    monkeypatch.setattr(runner,'run_dataset',fake_dataset)
    # worker locally substitutes the case loader; restore it after this test.
    monkeypatch.setattr(runner,'load_all_cases',runner.load_all_cases)
    original=AsyncHttpxClientWrapper.send
    asyncio.run(driver.worker(SimpleNamespace(phase='after',group='holdout',output=tmp_path/'out.json')))
    assert len(transport_calls)==limit
    assert json.loads(ledger.read_text())['attempts']==limit
    assert (tmp_path/'out.budget_exhausted.json').exists()
    assert AsyncHttpxClientWrapper.send is original
