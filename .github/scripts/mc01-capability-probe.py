"""Owner-approved diagnostic only. Reads the frozen R2 checkpoint and revokes its own temporary App token."""
import base64
import datetime as dt
import hashlib
import http.client
import json
import os
import re
from pathlib import Path
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import mc01_prod_runtime as rt
import mc01_prod_milestone as ms
from mc01_candidate import pin
from mc01_prod_source import Api, IndexDraftApi, IndexDraftSource, Source, OriginalProofs
from mc01_rb_intents import MILESTONE_AUTH, draft_checked

HEAD=os.environ.get('EXPECTED_PROVIDER_HEAD','65c0340c76317e381e3cfb35eeff97ada63f719f')
STORAGE='18e0cb0de1044a738f884cfe30d5fee33e87dc7c'
OUTPUT='6eb254895f175cad00941f92a4595c9d89cf8788'
CHECKPOINT='5e9170de503f646a820b8fee7413f5069f0d5a5f53877c603aa5f053a388c729'
SNAPSHOT='aafb6bf8b228247a4d1ff142796bb8d34d83b9cfeff6d7a148f0f4b3f02747ac'
DRAFT='483934243'
DRAFT_PIN='718e1c0d8ae66295d028b5b6cba6df674bde01a0a81768c0c0947f795f1390d5'
COMMITS=os.environ.get('EXPECTED_COMMITS_PIN','02185f3cca5bbe834942c64adfb594f9f0ccb7f8c07f4e6da53d7f4b39f60358')
RELEASES=os.environ.get('EXPECTED_MILESTONES_PIN','22f01da1ecd430f1be85bea2dbc849512d8da3507bbfd0a5542b3700f8db9be1')
DB='/repos/BeerBelgio/DataBrag'
INDEX='1383674086'
ENV=os.environ

def report(check, **values):
    print(json.dumps(dict(check=check, **values), sort_keys=True), flush=True)

def require(condition):
    if not condition:
        raise ValueError('invariant')

def request(token,path,check,method='GET'):
    require(method=='GET' or (method=='DELETE' and path=='/installation/token' and check=='app-revocation'))
    require(token and '\r' not in token and '\n' not in token)
    conn=http.client.HTTPSConnection('api.github.com',timeout=20)
    try:
        conn.request(method,path,headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json',
            'User-Agent':'DataBrag-MC01-capability-probe','X-GitHub-Api-Version':'2022-11-28'})
        response=conn.getresponse()
        header={k.lower():v for k,v in response.getheaders()}
        raw=response.read(12*1024*1024+1)
        require(len(raw)<=12*1024*1024)
        status=response.status
    finally:
        conn.close()
    report(check,http=status,retry_after='retry-after' in header,rate_remaining=header.get('x-ratelimit-remaining','') if
           header.get('x-ratelimit-remaining','').isdigit() else None)
    if method=='GET' and status==200 and check.startswith(('control','checkpoint','output','app-scope','app-bot','run','jobs')):
        return status,header,json.loads(raw)
    return status,header,None

def traced_exchange(label):
    transport=Api('unused-local-constructor',read_only=True)
    def exchange(method,path,headers,data):
        require(method=='GET' and data is None)
        status, response_headers, raw=transport._https(method,path,headers,data)
        h={k.lower():v for k,v in response_headers.items()}
        endpoint=('assets' if '/assets?' in path else 'release-list' if '/releases?' in path
                  else 'release-by-id' if '/releases/' in path else 'repository-or-proof')
        if label=='index-draft' or status!=200 or 'retry-after' in h:
            remaining=h.get('x-ratelimit-remaining','')
            report(label,endpoint=endpoint,http=status,retry_after='retry-after' in h,
                rate_remaining=int(remaining) if remaining.isdigit() else None)
        require('retry-after' not in h)
        return status,response_headers,raw
    return exchange

def read_variable(token,name,expected):
    status,headers,row=request(token,rt.CONTROL_PATH.rsplit('/',1)[0]+'/'+name,'control-'+name)
    require(status==200 and 'retry-after' not in headers and row['name']==name)
    value=row['value'].encode()
    report('control-pin-'+name,sha256=rt.sha(value),match=rt.sha(value)==expected)
    return rt.canonical(value,expected)

def control():
    token=ENV['CONTROL_READER']
    # Each GET is attempted and reported even if the other control is inaccessible.
    controls={}
    for name,p in [('MC01_RUNTIME_CONTROL',COMMITS),('MC01_MILESTONE_CONTROL',RELEASES)]:
        try:controls[name]=read_variable(token,name,p)
        except Exception as e:report('control-validation-'+name,result='BLOCKED',category=type(e).__name__)
    require(len(controls)==2)
    milestone=ms.bundle_checked(controls['MC01_MILESTONE_CONTROL'],RELEASES)
    runtime={'RECOVERY_DB_HEAD':HEAD,'RECOVERY_RUNTIME_WORKFLOW_SHA256':milestone['workflow']}
    cc=rt.control_checked(controls['MC01_RUNTIME_CONTROL'],COMMITS,runtime)
    return cc,milestone

def blob(credential,ref,path,check):
    status,_,data=request(credential,DB+'/contents/'+path+'?ref='+ref,check)
    require(status==200)
    if data['encoding']!='base64':
        status,_,data=request(credential,DB+'/git/blobs/'+data['sha'],check+'-blob')
        require(status==200)
    return base64.b64decode(data['content'])

def readers():
    cc,mc=control()
    central,reader=ENV['CENTRAL'],ENV['SOURCE_READER']
    require(len({central,reader,ENV['CONTROL_READER']})==3 and all((central,reader)))
    files={ms.STATE:blob(central,STORAGE,ms.STATE,'checkpoint'),ms.SNAPSHOT:blob(central,STORAGE,ms.SNAPSHOT,'checkpoint-snapshot')}
    require(rt.sha(files[ms.STATE])==CHECKPOINT and rt.sha(files[ms.SNAPSHOT])==SNAPSHOT)
    require(blob(central,OUTPUT,ms.SNAPSHOT,'output')==files[ms.SNAPSHOT])
    base,durable=ms.compatibility(files)
    core,_,meta,parts=rt.read_runtime(files)
    require(core['public_head']==OUTPUT and rt.consumer_state(files)==core)
    rt.check_rebind(cc['technical_rebind'],cc['enrollment'],parts[-1]['lanes']['COMMITS'])
    t=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    ms.Lane(mc,RELEASES,lambda:RELEASES,None,None,
        dict(candidate_head=HEAD,workflow_pin=mc['workflow'],isolated_root=rt.ISO_ROOT),lambda:t).admit(base,durable,t)
    require(ms.active(mc,t))
    if ENV.get('CHECK_MATERIAL')=='yes':
        material=rt.material_from_env(ENV,cc['material'])
        rt.material_checked(material,cc['material'],cc['public_material'])
        require(meta['public_material']==cc['public_material'])
        report('commits-runtime-material',result='PASS')
    sa=Api(reader,read_only=True,budget=1500,exchange=traced_exchange("source-reader"))
    ca=Api(central,read_only=True,budget=300,exchange=traced_exchange("central-reader"))
    proofs=OriginalProofs(sa,reader,ca,central,None)
    failures=[]
    for repository,config in mc['configs'].items():
        try:
            require(proofs.source_ready(config))
            report('source-ready',repo_id=repository,result='PASS')
        except Exception as e:
            failures.append(repository)
            report('source-ready',repo_id=repository,result='BLOCKED',category=type(e).__name__)
    require(not failures)

def source_inventory():
    from mc01_milestone_native import stable_scan
    reader=ENV['SOURCE_READER']
    require(reader and reader!=ENV['CENTRAL'])
    sa=Api(reader,read_only=True,budget=1500,exchange=traced_exchange("source-reader"))
    inv=stable_scan(sa)
    report('published-inventory',repositories=len(inv['sources']),sha256=pin(inv))
    # Fetch an original historical log through the source reader, only after binding the native run and job.
    b='/repos/BeerBelgio/index-html/actions/runs/49620289993'
    status,_,r=request(reader,b,'run-index-alternative')
    require(status==200 and r['id']==49620289993 and r['run_attempt']==1 and r['event']=='release' and
            r['workflow_id']==453763063 and r['conclusion']=='success' and r['head_branch']=='0.26.0')
    status,_,j=request(reader,b+'/attempts/1/jobs','jobs-index-alternative')
    require(status==200 and j['total_count']==1 and j['jobs'][0]['conclusion']=='success')
    job=j['jobs'][0]['id']
    log=subprocess.run(['gh','api','--allow-escape-sequences','--hostname','github.com','--method','GET',f'repos/BeerBelgio/index-html/actions/jobs/{job}/logs'],
        env={'PATH':ENV['PATH'],'GH_TOKEN':reader,'GH_PROMPT_DISABLED':'1'},stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=25)
    code=re.search(rb'HTTP (\d{3})',log.stderr)
    report("index-original-log-transport",http=(int(code[1]) if code else None) if log.returncode else 200)
    require(log.returncode==0 and 0<len(log.stdout)<=384*1024 and
            any(line.rstrip().endswith(b'MC01_MILESTONE_ALTERNATIVE_NO_CREDIT') for line in log.stdout.splitlines()))
    report('index-original-log',job=job,sha256=hashlib.sha256(log.stdout).hexdigest(),marker='MC01_MILESTONE_ALTERNATIVE_NO_CREDIT')

def app(role):
    token=ENV['APP_TOKEN']
    try:
        status,_,row=request(token,'/installation/repositories?per_page=100&page=1','app-scope')
        repository='BeerBelgio/index-html' if role=='publisher' else 'BeerBelgio/DiGEST'
        repo_id=1383674086 if role=='publisher' else 1472046653
        require(status==200 and row['total_count']==1 and [(v['id'],v['full_name']) for v in row['repositories']]==[(repo_id,repository)])
        from urllib.parse import quote
        slug=ENV['APP_SLUG']
        require(slug and slug.replace('-','').isalnum())
        status,_,bot=request(ENV['CENTRAL'],'/users/'+quote(slug+'[bot]',safe=''),'app-bot')
        require(status==200 and str(bot['id'])==ENV['EXPECTED_BOT'])
        report('app-identity',role=role,installation=int(ENV['INSTALLATION']),bot=bot['id'],repository_id=repo_id)
        if role=='publisher':
            require(ENV['INSTALLATION']=='192854505')
            api=IndexDraftApi(token,exchange=traced_exchange("index-draft"))
            # Bind the probe to the same locator without depending on the Control Reader.
            from mc01_rb_intents import MILESTONE_CONFIG
            source=IndexDraftSource(api,INDEX,{'schema':MILESTONE_CONFIG,'repository':INDEX})
            matches=[r for r in source.pages('/releases') if r['draft'] and r['tag_name']=='0.27.0']
            require(len(matches)==1 and str(matches[0]['id'])==DRAFT)
            d=source.draft(DRAFT)
            h=draft_checked(d,dict(schema=MILESTONE_AUTH,draft=DRAFT,tag='0.27.0',
                target='9fb05db74e4308515f12ff3fe457a9d3240436cf',prerelease=False))
            require(h==DRAFT_PIN and not d['assets'])
            report('index-draft',id=DRAFT,sha256=h,assets=len(d['assets']),result='PASS')
        else:
            status,_,_=request(token,'/repos/BeerBelgio/DiGEST/actions/workflows/446945060','renderer-workflow')
            require(status==200)
    finally:
        status,_,_=request(token,'/installation/token','app-revocation',method='DELETE')
        post,_,_=request(token,'/installation/repositories?per_page=100&page=1','app-reuse')
        require(status==204 and post==401)

if __name__=='__main__':
    try:
        require(re.fullmatch('[a-f0-9]{40}',HEAD) and all(re.fullmatch('[a-f0-9]{64}',v) for v in (COMMITS,RELEASES)))
        mode=sys.argv[1]
        if mode=='readers':readers()
        elif mode=='source':source_inventory()
        elif mode in ('publisher','renderer'):app(mode)
        else:raise ValueError('mode')
        report(mode,result='PASS')
    except Exception as e:
        report('probe',result='BLOCKED',category=type(e).__name__)
        sys.exit(1)
