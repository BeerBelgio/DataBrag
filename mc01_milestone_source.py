"""Eight-source receipt contract preview. Not a publisher or live authority.
The real R2 workflow must verify the minimal durable B2 intent from the central
writer and its independent config before issuing a native receipt. This seam
qualifies field binding, not GitHub grant or original-log provenance.
"""
from mc01_candidate import checked, digest, native_id, oid, pin, require, utc, OWNER
from mc01_milestones import REGISTRY, identity, tag_identity

CALLER='.github/workflows/mc01-controlled-milestone-receipt.yml'


def receipt_preview(event, context, run, intent, ip, armed):
    checked(intent,ip)
    require(set(intent)=={'schema','scope','repository','release','tag','target','prerelease',
                         'boundary','config','attempt_head','executor','workflow_id','intent_at'}
            and intent['schema']=='mc01-milestone-intent-preview/1'
            and intent['scope']=='ISOLATED_FIXTURE_ONLY','isolated intent preview only')
    r=intent['repository']; identity(r,intent['release']);tag_identity(r,intent['tag'])
    require(armed==[r] and oid(intent['target']) and oid(intent['attempt_head'])
            and all(digest(intent[k]) for k in ('boundary','config'))
            and type(intent['prerelease']) is bool and type(intent['executor']) is int
            and intent['executor']>0 and intent['executor']!=OWNER
            and native_id(intent['workflow_id']),'armed producer identity')
    if event.get('action')!='published' or context.get('GITHUB_EVENT_NAME')!='release':
        return 'IGNORE_NOT_PUBLICATION',None
    x=event['release']; actor=intent['executor']; run_id=context['GITHUB_RUN_ID']
    require(str(event['repository']['id'])==r and event['repository']['full_name']==REGISTRY[r]
            and str(context['GITHUB_REPOSITORY_ID'])==r and context['GITHUB_REPOSITORY']==REGISTRY[r]
            and event['sender']['id']==actor and context['GITHUB_ACTOR_ID']==str(actor)
            and context['GITHUB_RUN_ATTEMPT']=='1' and native_id(run_id)
            and context['GITHUB_REF']=='refs/tags/'+intent['tag'] and context['GITHUB_SHA']==intent['target'], 'source context')
    require(str(x['id'])==intent['release'] and x['tag_name']==intent['tag'] and x['draft'] is False
            and x['prerelease'] is intent['prerelease'] and utc(x['published_at'])>=utc(intent['intent_at']), 'initial milestone binding')
    require(str(run['id'])==run_id and str(run['workflow_id'])==intent['workflow_id']
            and run['path']==CALLER and run['event']=='release' and run['run_attempt']==1
            and str(run['repository']['id'])==str(run['head_repository']['id'])==r
            and run['actor']['id']==run['triggering_actor']['id']==actor and run['head_sha']==intent['target']
            and run['status'] in ('in_progress','completed') and
            (run['status']!='completed' or run['conclusion']=='success'), 'native run fixture binding')
    return 'PREVIEW_NO_CREDIT',{'schema':'mc01-milestone-receipt-preview/1','scope':'ISOLATED_FIXTURE_ONLY',
              'intent':ip,'repository':r,'release':intent['release'],'tag':intent['tag'],
              'target':intent['target'],'prerelease':intent['prerelease'],'published_at':x['published_at'],
              'executor':actor,'run':run_id,'attempt':1}
