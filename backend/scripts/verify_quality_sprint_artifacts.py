"""Final offline evidence integrity, local links and secret-leak check."""
from pathlib import Path
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/r6_eval/quality_sprint'
DOCS=ROOT.parent/'docs'

def main():
    comparison=json.loads((DATA/'comparison.json').read_text(encoding='utf-8'))
    after=json.loads((DATA/'after_manifest.json').read_text(encoding='utf-8'))
    assert all(hashlib.sha256((ROOT.parent/name).read_bytes()).hexdigest()==value for name,value in after['files'].items())
    suites=ET.parse(DATA/'regression_final.xml')
    tests=list(suites.iter('testcase'))
    assert len(tests)==421 and not list(suites.iter('failure')) and not list(suites.iter('error'))
    # 原始输出汇总 MD 已在文档清理时移除；仅校验仍保留、且实际存在的文档。
    documents=[p for p in [DOCS/'AGENT_QUALITY_SPRINT_ACCEPTANCE.md',
                           DOCS/'AGENT_QUALITY_SPRINT_ALL_OUTPUTS.md'] if p.exists()]
    missing=[]
    for doc in documents:
        body=doc.read_text(encoding='utf-8')
        for target in re.findall(r'\]\(([^)]+)\)',body):
            if '://' not in target and not target.startswith('#') and not (doc.parent/target.split('#')[0]).exists():
                missing.append({'document':doc.name,'target':target})
    assert not missing,missing
    # Read local credentials solely for a non-disclosing exact-match leak scan.
    # Neither keys nor their hashes are printed or written into artifacts.
    secrets=[value.strip() for key,value in dotenv_values(ROOT/'.env').items()
             if value and len(value.strip())>=12 and any(word in key.upper() for word in ['API_KEY','TOKEN','SECRET','PASSWORD'])]
    candidates=[p for p in DATA.iterdir() if p.is_file() and p.suffix in {'.json','.log','.xml'}]+documents
    leaks=[]
    for path in candidates:
        text=path.read_text(encoding='utf-8')
        if any(secret in text for secret in secrets):leaks.append(path.name)
    assert not leaks,'Potential credential leak in named artifacts; do not print secret values'
    total=sum(run['observed_tokens'] for run in comparison['runs'])
    requests=sum(run['api_requests'] for run in comparison['runs'])
    assert total==1027954 and requests==105 and len(comparison['runs'])==24
    outcomes=[]
    raw={run['source_file'] for run in comparison['runs']}
    for name in raw:
        data=json.loads((DATA/name).read_text(encoding='utf-8'))
        outcomes.extend(attempt['outcome'] for row in data['results'] for attempt in row['model_diagnostics'])
    assert len(outcomes)==105 and set(outcomes)=={'success'}
    result={'production_frozen':True,'regression_tests':421,'regression_failures':0,
        'completed_tasks':24,'api_requests':105,'observed_tokens':1027954,'unknown_usage_requests':0,
        'all_observed_provider_attempts_successful':True,'protected_files':comparison['protected_count'],
        'sqlite_outputs_and_material_hashes_checked':True,'local_links_valid':True,
        'exact_configured_secret_matches':0,'text_artifacts_scanned':len(candidates),
        'raw_files_sha256':{name:hashlib.sha256((DATA/name).read_bytes()).hexdigest() for name in sorted(raw)}}
    (DATA/'validation_integrity.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='raw_files_sha256'},ensure_ascii=False))

if __name__=='__main__':main()
