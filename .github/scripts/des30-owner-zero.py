"""Read-only qualification of exact public RELEASES 25 checkpoint. No network/writer."""
import sys
from pathlib import Path
from copy import deepcopy
from mc01_candidate import pin
from mc01_recovery import STATE,SNAPSHOT
from mc01_prod_milestone import compatibility,pack,preserve_state
from mc01_owner_state import KEY,OwnerLane
from test_mc01_owner_state import grant
import mc01_prod_runtime as rt

p=Path(sys.argv[1]);files={STATE:(p/'checkpoint').read_bytes(),SNAPSHOT:(p/'snapshot').read_bytes()}
assert files[SNAPSHOT]==(p/'output').read_bytes()
core,doc,*_=rt.read_runtime(files);assert doc['metrics']['RELEASES']['value']==25
base,s=compatibility(files);at=s['projection_at'];g=grant(s,at)
lane=OwnerLane(g,pin(g),lambda:pin(g),lambda *a:None,lambda:at)
new=lane.admit(s,at,owner_reconcile=True);preserve_state(s,new)
result=pack(base,new)
assert result[SNAPSHOT]==files[SNAPSHOT]
after,adoc,*_=rt.read_runtime(result)
assert after==core and adoc==doc
assert new[KEY]['origins']=={} and new['journal']==s['journal'] and new['reserved']==s['reserved']
assert rt.consumer_state(result)==rt.consumer_state(files)
print('OWNER_ZERO_EXACT_CHECKPOINT_PASS releases=25 snapshot=byte-identical all-credits=unchanged')
