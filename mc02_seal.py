"""Validation of a common minimized historical receipt. No new boundary grant."""
from mc01_candidate import BASE,checked,digest,pin,require
from mc02_recovery import LANES
def validate_seal(doc,dp):
    d=checked(doc,dp)
    require(d['schema']=='mc02-common-seal-candidate/1' and d['scope']=='NO_CREDIT_PRIVATE_COORDINATION' and d['new_credits']==0 and digest(d['archive_sha256']) and set(d['lanes'])==set(LANES),'seal binding')
    for n,l in d['lanes'].items():
        require(l['baseline']==BASE[n] and all(type(l[k]) is int and l[k]>=0 for k in ('historical_events','mapped_represented','unresolved')),'baseline inventory')
        groups=[set(l[k]) for k in ('represented','review','transition')]
        require(all(l[k]==sorted(s) and all(digest(x) for x in s) for k,s in zip(('represented','review','transition'),groups)) and not (groups[0]&groups[1] or groups[1]&groups[2] or groups[0]&groups[2]),'partition')
        require(l['mapped_represented']==len(groups[0]) and l['mapped_represented']<=BASE[n],'represented count')
    require(d['historical_disjunction']=='NOT_PROVEN' and d['status'] in ('PREPARATION_ONLY','HOLD_UNMAPPED_HISTORY'),'no scope certificate')
    return d
