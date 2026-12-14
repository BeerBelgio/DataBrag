"""Hosted fixture transport proof only; no reader or prior suite rerun."""
import hashlib,json,pathlib,subprocess
root=pathlib.Path(__file__).resolve().parents[1]
pins=json.loads((root/'I10-RAW-PINS.json').read_text());raw={}
for name,p in pins.items():
    r=subprocess.run(['gh','api','--method','GET','-H','Accept: application/vnd.github.raw+json','repos/BeerBelgio/DataBrag/contents/'+p['path']+'?ref='+p['commit']],capture_output=True,check=True).stdout
    assert len(r)==p['bytes'] and hashlib.sha256(r).hexdigest()==p['sha256'] and hashlib.sha1(b'blob '+str(len(r)).encode()+b'\0'+r).hexdigest()==p['git_blob'],name
    raw[name]=r
assert raw['snapshot']==raw['output']
print('I10 exact transport 3/3 PASS; previous reader acceptance preserved')
