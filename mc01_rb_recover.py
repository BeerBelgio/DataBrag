"""Recovery-only path from the durable journal, not the cancelled workflow.
No publisher, dispatch or authorization port. No source mutation.
"""
from mc01_candidate import require,pin,utc
from mc01_rb_state import read_rb,reconcile
from mc01_rb_intents import local,request_key
from mc01_rb_pilot_scope import require_seal,source_locator

def recover(storage,gate,c,cp,port,at):
    local(storage);tip,files=storage.current();require(tip is not None,'pilot checkpoint missing')
    _,_,j=read_rb(files);require_seal(j,c,cp)
    require(port.scope=='ISOLATED_ONLY' and not hasattr(port,'publish') and not hasattr(port,'authorization'),'recovery port must be read only')
    k=request_key(c['repository'],gate['draft_id']);i=j['intents'].get(k)
    if i is None:return tip,'NO_INTENT'
    a=i['origin']['authorization']
    require(i['origin']['config_pin']==cp and a['repository']==c['repository'] and a['tag']==gate['draft_tag'] and a['target']==gate['target'],'recovery original intent binding')
    if k in j['conflicts']:return tip,'HOLD_CONFLICT'
    if i['resolution'] is not None:return tip,i['resolution']['status']
    if i['attempt'] is None:return tip,'HOLD_UNATTEMPTED'
    head=reconcile(storage,k,port,at);_,_,new=read_rb(storage.read(head))
    if k in new['conflicts']:return head,'HOLD_CONFLICT'
    res=new['intents'][k]['resolution']
    return head,res['status'] if res else 'HOLD_UNRESOLVED'
