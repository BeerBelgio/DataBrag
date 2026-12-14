"""Pilot identities only. No mutation of the production source registry."""
from mc01_candidate import native_id,require,pin,checked
from mc01_adapters import LOCATORS
CUSTODY='BeerBelgio/mc01-rb-pilot-custody'
SANDBOX='BeerBelgio/mc01-rb-pilot-sandbox'
LIVE_IDS=set(LOCATORS)|{'1471968926','1472046653','1432354652','1420481523'}
REF='refs/heads/mc01-rb-pilot-storage'
def source_locator(c):
    r=c['repository']
    if c.get('schema')=='mc01-controlled-source/2':
        from mc01_milestones import REGISTRY
        require(r in REGISTRY and 'pilot_kind' not in c and 'control_repository' not in c,'milestone source identity')
        return REGISTRY[r]
    if r in LOCATORS:
        require(c.get('source_locator',LOCATORS[r])==LOCATORS[r] and c.get('pilot_kind','PRODUCT')=='PRODUCT','product locator')
        return LOCATORS[r]
    require(native_id(r) and r not in LIVE_IDS and c.get('source_locator')==SANDBOX and c.get('pilot_kind')=='SANDBOX','explicit sandbox identity')
    return SANDBOX
def control_identity(c):
    if 'control_repository' not in c:return '1471968926','BeerBelgio/DataBrag' # legacy synthetic only
    r=c['control_repository']
    require(native_id(r) and r not in LIVE_IDS and r!=c['repository'] and c['control_locator']==CUSTODY,'dedicated custody identity')
    return r,CUSTODY
def seal(c,cp):
    checked(c,cp);r,name=control_identity(c)
    require(name==CUSTODY,'pilot custody required')
    return dict(schema='mc01-rb-pilot-seal/1',scope='NO_CREDIT',repository=c['repository'],source=source_locator(c),
                control_repository=r,config_pin=cp,boundary=c['boundary'])
def require_seal(j,c,cp):
    require(j.get('pilot_seal')==seal(c,cp),'pilot seal missing or changed')
