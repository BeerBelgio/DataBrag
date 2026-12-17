"""Read-only, exact-checkpoint native preview. Runs only in isolated branch CI."""
import json, os, sys
from pathlib import Path
from collab01 import preview, SOURCES
from mc01_prod_runtime import consumer_state, STATE, SNAPSHOT
from snapshot_provider import sha
from transport import Rest

root=Path(sys.argv[1])
raw=(root/'snapshot').read_bytes()
files={STATE:(root/'checkpoint').read_bytes(),SNAPSHOT:raw}
core=consumer_state(files)
assert core['public_head']=='a95719425af8793dc0c4b208915049bb9ae4cd1a'
assert core['public_pin']==sha(raw)=='16a4481a8a2b164b5a66627ee395d227c104ef8cba13b7aab696b4443920559f'
assert core['standing']=='9673f7993d91a33312549394e0a1ddd69ae6a6c428b7b0cf45ea699e7f47df1c'
doc=json.loads(raw)
assert all(p['collaboration'] is None for p in doc['projects'])
assert doc['metrics']['RELEASES']['value']==25
heads={rid:core['scopes'][rid]['commit']['head'] for rid in SOURCES}
authority=Path('fixtures/collab01-isolated.json').read_bytes()
assert sha(authority)==os.environ['COLLAB01_FIXTURE_PIN']
def run(records, snapshot):
    tr=Rest([s['locator'] for s in SOURCES.values()],budget=100,api_version='2022-11-28',
            live=True,token=lambda:os.environ['GH_TOKEN'],min_remaining=100,max_bytes=8*1024*1024)
    result,after=preview(snapshot,sha(snapshot),records,authority,sha(authority),doc['cutoff'],tr,heads)
    assert all(r['status']==200 for r in tr.receipts)
    return result,after,tr.requests
old=core['workflow_evidence']
candidate,records,n=run(old,raw)
next_doc=json.loads(candidate)
assert [p['id'] for p in next_doc['projects'] if p['collaboration'] is True]==['index-html']
assert len(records['collaboration'])==len(old['collaboration'])+1
assert all(records['collaboration'][k]==v for k,v in old['collaboration'].items())
added=[v for k,v in records['collaboration'].items() if k not in old['collaboration']]
assert added==[dict(repository='1383674086',pr='5517017105',number=16,
                   head='9d4f76e5974728eee17dbcc2040de2e51ec1cb9f',
                   merge='9d4f76e5974728eee17dbcc2040de2e51ec1cb9f',
                   execution='EXTERNAL',accepted_by_owner=True)]
assert all(next_doc['metrics'][k]['value']==v['value'] for k,v in doc['metrics'].items())
assert next_doc['cutoff']==doc['cutoff'] and next_doc['sources']==doc['sources']
again,again_records,n2=run(records,candidate)
assert again==candidate and again_records==records
(root/'candidate.json').write_bytes(candidate)
print('COLLAB01_NATIVE_PREVIEW_PASS',json.dumps(dict(credit=0,publication_authorized=False,
      source='1383674086',pr='5517017105',projects=10,collaboration='index-html',
      old_snapshot=sha(raw),candidate_snapshot=sha(candidate),requests=n+n2,replay='BYTE_IDENTICAL'),sort_keys=True))
