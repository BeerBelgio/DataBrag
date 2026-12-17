"""Render local before/after snapshots with exact unmodified DiGEST."""
import json, sys
from pathlib import Path
from lxml import etree
from development.spathiphyllum.recovery_hosted import render_production
from development.spathiphyllum.recovery_consumer import artistic_input
from snapshot_provider import sha

root=Path(sys.argv[1])
old=json.loads((root/'snapshot').read_bytes())
new=json.loads((root/'candidate.json').read_bytes())
a,am,ad,_=render_production(old)
b,bm,bd,_=render_production(new)
assert a!=b and ad==bd and len(am)==len(bm)==10
assert all({k:v for k,v in x.items() if k not in ('collaboration','variegation')} ==
           {k:v for k,v in y.items() if k not in ('collaboration','variegation')} for x,y in zip(am,bm))
assert [m['id'] for m in bm if m['variegation']]==['index-html']
assert not any(m['variegation'] for m in am)
assert artistic_input(old)['panel']==artistic_input(new)['panel']
def filters(svg):return len(etree.fromstring(svg).xpath('.//*[local-name()="filter"]'))
assert filters(b)==filters(a)+1
(root/'before.svg').write_bytes(a);(root/'after.svg').write_bytes(b)
print('COLLAB01_RENDER_PREVIEW_PASS',json.dumps(dict(credit=0,publication_authorized=False,
      old_svg=sha(a),new_svg=sha(b),filters_before=filters(a),filters_after=filters(b),
      unchanged_geometry=True,unchanged_panel=True),sort_keys=True))
