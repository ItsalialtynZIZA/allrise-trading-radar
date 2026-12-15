"""Check open-source release for credentials and unexpected endpoints."""
from pathlib import Path
import re,sys
root=Path(__file__).resolve().parents[1]
blocked={'.env','.env.local','.env.production','credentials.json','telegram-settings.json','telegram-delivery.json','telegram-controls.json','binance-account.json','monitor.json'}
secret_patterns=[
 re.compile(r'gh[pousr]_[A-Za-z0-9]{25,}'),
 re.compile(r'github_pat_[A-Za-z0-9_]{30,}'),
 re.compile(r'sk-(?:proj-)?[A-Za-z0-9_-]{25,}'),
 re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
 re.compile(r'[0-9]{7,}:[A-Za-z0-9_-]{35,}'),
]
errors=[]; scanned=0
for file in root.rglob('*'):
    if not file.is_file() or any(x in ('.git','__pycache__','node_modules') for x in file.relative_to(root).parts): continue
    if file.name in blocked or file.suffix.lower() in ('.pem','.key','.p12','.pfx','.db','.sqlite'):
        errors.append('Forbidden secret/private file: '+str(file.relative_to(root)));continue
    try: text=file.read_text(encoding='utf-8')
    except UnicodeDecodeError: errors.append('Unexpected binary: '+str(file.relative_to(root)));continue
    scanned+=1
    if any(p.search(text) for p in secret_patterns):errors.append('Possible credential in '+str(file.relative_to(root)))
    prohibited=('/fapi/v1/'+'order','/fapi/v1/'+'algoOrder','/fapi/v2/'+'account','/fapi/v3/'+'account','/fapi/v3/'+'balance','/fapi/v3/'+'positionRisk','X-MBX-'+'APIKEY')
    if any(endpoint in text for endpoint in prohibited):errors.append('Forbidden exchange private/trade API in '+str(file.relative_to(root)))
if errors:
    print('\n'.join(errors),file=sys.stderr);raise SystemExit(1)
print(f'Security scan passed: {scanned} text files; no credential patterns detected')
