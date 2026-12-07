import asyncio
import importlib.util
import json
from pathlib import Path
import httpx2
import pytest
from openai._base_client import AsyncHttpxClientWrapper

spec=importlib.util.spec_from_file_location('qs_budget',Path(__file__).resolve().parents[1]/'scripts/quality_sprint_budget.py')
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

@pytest.mark.parametrize('request_limit,token_limit,expected',[(0,1000000,0),(1,1000000,1),(10,1,0),(10,40000,1)])
def test_sdk_request_and_token_caps(monkeypatch,tmp_path,request_limit,token_limit,expected):
    path=tmp_path/'budget.json'
    path.write_text(json.dumps({'request_limit':request_limit,'token_limit':token_limit,'attempts':0,'reserved_tokens':0,'observed_tokens':0,'unknown_usage_requests':0,'by_run':{}}))
    budget=module.ExperimentBudget(path,'synthetic')
    sent=[]
    async def handler(request):
        sent.append(1)
        return httpx2.Response(200,json={'usage':{'prompt_tokens':10000,'completion_tokens':10}})
    monkeypatch.setattr(AsyncHttpxClientWrapper,'send',budget.wrap(AsyncHttpxClientWrapper.send,'synthetic.test'))
    async def run():
        async with AsyncHttpxClientWrapper(transport=httpx2.MockTransport(handler)) as client:
            for _ in range(2):
                await client.post('https://synthetic.test/v1',json={'max_tokens':100,'messages':[]})
    with pytest.raises(module.BudgetExhausted):asyncio.run(run())
    assert len(sent)==expected
    ledger=budget.read()
    assert ledger['attempts']==expected
    assert ledger['observed_tokens']==expected*10010
    assert ledger['reserved_tokens']==0

def test_unknown_usage_keeps_reserve_and_never_records_prompt(tmp_path):
    path=tmp_path/'budget.json'
    path.write_text(json.dumps({'request_limit':150,'token_limit':1500000,'attempts':0,'reserved_tokens':0,'observed_tokens':0,'unknown_usage_requests':0,'by_run':{}}))
    budget=module.ExperimentBudget(path,'synthetic')
    reservation=budget.reserve(json.dumps({'max_tokens':100,'messages':[{'content':'synthetic-private-text'}]}).encode())
    budget.settle(reservation,None)
    ledger=budget.read()
    assert ledger['reserved_tokens']==reservation and ledger['unknown_usage_requests']==1
    assert 'synthetic-private-text' not in path.read_text()

@pytest.mark.parametrize('payload',[{'stream':True,'max_tokens':100},{'messages':[]}])
def test_unbounded_payload_stops_without_spend(tmp_path,payload):
    budget=module.ExperimentBudget(tmp_path/'unused','synthetic')
    with pytest.raises(module.BudgetExhausted):budget.reserve(json.dumps(payload).encode())
