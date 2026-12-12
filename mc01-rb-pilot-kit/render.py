"""Render candidate workflow kit; never install or mutate a repository."""
import argparse
from pathlib import Path
import re
def render(src,db,des):
    if not all(re.fullmatch('[a-f0-9]{40}',x) for x in (db,des)):raise ValueError('exact SHA required')
    source=Path(src)
    return {p.name.removesuffix('.template'):p.read_text().replace('@EXACT_ACCEPTED_DATABRAG_CODE_SHA@',db).replace('@EXACT_ACCEPTED_DES_CENTRAL_SHA@',des) for p in source.glob('*.yml.template')}
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('databrag_sha');a.add_argument('des_sha');a.add_argument('output');x=a.parse_args()
    out=Path(x.output);out.mkdir(exist_ok=False)
    for name,value in render(Path(__file__).parent,x.databrag_sha,x.des_sha).items():(out/name).write_text(value)
