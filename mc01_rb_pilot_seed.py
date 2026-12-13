"""Prepare NO_CREDIT pilot checkpoint bytes, never write GitHub.
Use a separately reviewed minimized checkpoint input; no production ref.
"""
from mc01_candidate import checked,require,pin
from mc01_rb_state import read_rb,pack
from mc01_rb_pilot_scope import seal
from mc01_i4_state import read_i4

def prepare(files,config,cp,bundle,bp):
    checked(bundle,bp);require(bundle['config']==config,'pilot bundle')
    checked(bundle['scope'],config['scope_pin']);checked(bundle['bootstrap'],config['bootstrap_pin'])
    require(pin(sorted(bundle['denied']))==config['denied_pin'],'pilot exclusion')
    inner,r,j=read_rb(files);core,ext,_,doc,_,_=read_i4(inner)
    require(not j['intents'] and not j['conflicts'] and not j['alternatives'] and 'pilot_seal' not in j and
            not core['credits']['RELEASES'] and not core['credits']['COMMITS'],'no credit pilot seed')
    j=dict(j,pilot_seal=seal(config,cp))
    return pack(inner,r,j)
