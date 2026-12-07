"""Experiment-only SDK HTTP request and conservative token reservation gate."""
import json
from pathlib import Path

class BudgetExhausted(BaseException):
    pass

class ExperimentBudget:
    def __init__(self,path: Path,run: str):
        self.path,self.run=path,run

    def read(self):
        return json.loads(self.path.read_text(encoding='utf-8'))

    def write(self,ledger):
        self.path.write_text(json.dumps(ledger,indent=2),encoding='utf-8')

    def reserve(self,body: bytes):
        payload=json.loads(body)
        # This Harness uses non-streaming completions with explicit caps.
        # UTF-8 byte length is deliberately more conservative than token estimates;
        # extra protocol allowance and double bytes avoid spending to the edge.
        cap=payload.get('max_completion_tokens',payload.get('max_tokens'))
        if payload.get('stream') or not isinstance(cap,int) or cap<=0:
            raise BudgetExhausted('Unbounded/streaming request cannot be reserved')
        reservation=2*len(body)+32768+cap
        ledger=self.read()
        if ledger['attempts']>=ledger['request_limit'] or ledger['observed_tokens']+ledger['reserved_tokens']+reservation>ledger['token_limit']:
            raise BudgetExhausted('Request or conservative token budget reached')
        ledger['attempts']+=1
        ledger['reserved_tokens']+=reservation
        entry=ledger['by_run'].setdefault(self.run,{'attempts':0,'observed_tokens':0,'unknown_usage_requests':0})
        entry['attempts']+=1
        self.write(ledger)
        return reservation

    def settle(self,reservation,usage):
        ledger=self.read()
        entry=ledger['by_run'][self.run]
        if isinstance(usage,dict) and all(isinstance(usage.get(k),int) and usage[k]>=0 for k in ('prompt_tokens','completion_tokens')):
            total=usage['prompt_tokens']+usage['completion_tokens']
            ledger['observed_tokens']+=total
            entry['observed_tokens']+=total
            ledger['reserved_tokens']-=reservation
            if total>reservation:
                ledger['reservation_anomaly']=True
                self.write(ledger)
                raise BudgetExhausted('Usage exceeded conservative reservation; stopped')
        else:
            # Timeout/unknown usage may have been billed. Never release its reserve.
            ledger['unknown_usage_requests']+=1
            entry['unknown_usage_requests']+=1
        self.write(ledger)

    def wrap(self,send,host):
        async def gated(client,request,*args,**kwargs):
            if request.url.host!=host:
                return await send(client,request,*args,**kwargs)
            reservation=self.reserve(request.content)
            settled=False
            try:
                response=await send(client,request,*args,**kwargs)
                await response.aread()
                try: usage=response.json().get('usage')
                except (ValueError,AttributeError):usage=None
                settled=True
                self.settle(reservation,usage)
                return response
            finally:
                if not settled:self.settle(reservation,None)
        return gated
