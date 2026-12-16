"""Read-only DES28 hosted receipt diagnostic; no remote writer."""
import base64, hashlib, json, os, re, subprocess, sys, tempfile, traceback
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
sys.dont_write_bytecode=True
PROVIDER='1fd42792ffb69066137f02152c6b530f8ee6543f'
STORAGE='c36712883c2584e599a227d29cb286b69e29d9ca'
OUTPUT='d1a734490de5d0de82fb4fd2f3ef551f49cc2961'
INTENT='cb5e9410b7c46403ef5070f0b366dd5a33364c032dd55c9cbc63555584eedbc0'
NATIVE='70fab481d563d7572db05e88d961a29b57a0bfe4e081a1f2914b0aa2b2e74a3a'
SNAP='3be86ac4267ba2a8c2241c18bf708fc36eb5448441bd0ed6f03c740bb92f7869'
REPO='BeerBelgio/DataBrag'
DB='/repos/'+REPO
URL='https://github.com/'+REPO+'.git'
AT='2026-12-16T14:52:45Z'
STAGE='setup'

def report(event,**fields):
    print('DES28_DIAGNOSTIC '+json.dumps(dict(event=event,**fields),sort_keys=True),flush=True)

def need(ok):
    if not ok: raise ValueError('diagnostic invariant')

def stage(name):
    global STAGE
    STAGE=name
    report('stage',name=name)

def fault(exc):
    frames=[{'file':Path(f.filename).name,'line':f.lineno}
            for f in traceback.extract_tb(exc.__traceback__)
            if re.fullmatch(r'[A-Za-z0-9_.-]+\.py',Path(f.filename).name)]
    return dict(category=type(exc).__name__,frames=frames[-12:])

def endpoint(path):
    for fragment, label in [('/variables/','control'),('/contents/','blob'),
         ('/jobs','jobs'),('/runs','runs'),('/actions/workflows/','workflow'),
         ('/releases/','release-or-assets'),('/releases','inventory'),
         ('/git/','git-read'),('/commits/','commit')]:
        if fragment in path:return label
    return 'repository'

def api_for(token,role):
    from mc01_prod_source import Api
    api=Api(token,read_only=True,budget=1500 if role=='source' else 200)
    original=api.exchange
    def exchange(method,path,headers,data):
        need(method=='GET' and data is None)
        status,h,raw=original(method,path,headers,data)
        report('api',role=role,endpoint=endpoint(path),http=status,bytes=len(raw))
        return status,h,raw
    api.exchange=exchange
    return api

def safe_git(cwd,args,env,data=None):
    p=subprocess.run(['/usr/bin/git','-C',str(cwd),'-c','core.hooksPath=/dev/null',
        '-c','credential.helper=','-c','http.followRedirects=false',*args],
        env=env,input=data,capture_output=True,timeout=90)
    need(p.returncode==0)
    return p.stdout

def main():
    import mc01_prod_runtime as rt
    import mc01_prod_milestone as ms
    from mc01_candidate import pin
    from mc01_prod_source import OriginalProofs
    stage('runtime-pin')
    head=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    need(head==os.environ['GITHUB_SHA'])
    changed=subprocess.check_output(['git','diff','--name-only',PROVIDER,head],text=True).splitlines()
    need(set(changed)=={'.github/scripts/des28-recovery-probe.py','.github/workflows/des28-recovery-probe.yml'})
    central=os.environ['CENTRAL']
    stage('pinned-checkpoint')
    def read(ref,path):
        row=rt.get_json(DB+'/contents/'+path+'?ref='+ref,central,limit=2*1024*1024)
        need(row['encoding']=='base64')
        return base64.b64decode(row['content'])
    files={ms.STATE:read(STORAGE,ms.STATE),ms.SNAPSHOT:read(STORAGE,ms.SNAPSHOT)}
    need(files[ms.SNAPSHOT]==read(OUTPUT,ms.SNAPSHOT) and rt.sha(files[ms.SNAPSHOT])==SNAP)
    core,doc,_,_=rt.read_runtime(files)
    need(core['public_head']==OUTPUT and core['public_pin']==SNAP and doc['metrics']['RELEASES']['value']==22)
    base,old=ms.compatibility(files)
    item=old['journal']['intents'][INTENT]
    need(item['attempt'] is not None and item['resolution'] is None and not old['adopted'] and not old['journal']['conflicts'])
    cfg=item['origin']['config']; ca=api_for(central,'central')
    stage('central-pinned-reusable')
    raw=OriginalProofs._blob(ca,'BeerBelgio/Digital-EcoSystem',cfg['receipt_ref'],cfg['receipt_reusable'])
    need(rt.sha(raw)==cfg['receipt_verifier'])
    stage('central-pinned-publisher')
    raw=OriginalProofs._blob(ca,REPO,cfg['workflow_sha'],'.github/workflows/mc01-controlled-publish.yml')
    need(rt.sha(raw)==cfg['dispatch_workflow_sha256'])
    stage('central-workflow-metadata')
    row,_=ca.request('GET',DB+'/actions/workflows/'+cfg['workflow_id'])
    need(str(row['id'])==cfg['workflow_id'] and row['state']=='active')
    report('central-proof',result='PASS')
    if sys.argv[1:]==['central']:
        report('result',result='CENTRAL_READ_PASS_NO_CREDIT',remote_writes=0)
        return
    need(sys.argv[1:]==['hosted'])
    from mc01_release_transport import ReleaseRest
    from mc01_milestones import REGISTRY
    from mc01_milestone_native import stable_scan
    from recovery_git import GitFiles
    from recovery_standing import now
    reader=os.environ['SOURCE_READER']; control=os.environ['CONTROL_READER']
    need(all((reader,control,central)) and len({reader,control,central})==3)
    def guard():
        for name,expected in [('main',head),('storage',STORAGE),('snapshot-output',OUTPUT)]:
            need(rt.get_json(DB+'/git/ref/heads/'+name,central)['object']['sha']==expected)
    guard()
    stage('independent-control')
    expected=pin(old['history'][-1])
    e={ms.CONTROL_ENV:os.environ[ms.CONTROL_ENV],'GH_TOKEN':central,'MC01_CONTROL_READ_TOKEN':control}
    need(e[ms.CONTROL_ENV]==expected)
    def reread():return ms.read_control(e,rt.get_json)
    b=reread()
    need(b==old['history'][-1] and b['candidate']==PROVIDER)
    sa=api_for(reader,'source')
    transport=ReleaseRest(list(REGISTRY.values()),budget=300,api_version='2022-11-28',
                          live=True,token=lambda:reader,min_remaining=50)
    original=transport._exchange
    def trace(target,headers):
        wire=original(target,headers)
        report('native-transport',endpoint=endpoint(target),http=wire.status,bytes=len(wire.body))
        return wire
    transport._exchange=trace
    proofs=OriginalProofs(sa,reader,ca,central,transport)
    original_receipt=proofs.read_receipt
    def receipt(adapter,job,label):
        report('receipt-start',job=job)
        raw=original_receipt(adapter,job,label)
        report('receipt-result',job=job,found=raw is not None)
        return raw
    proofs.read_receipt=receipt
    lane=ms.Lane(b,expected,lambda:pin(reread()),lambda:stable_scan(sa,draft_visibility=False),
                 proofs,dict(candidate_head=PROVIDER,workflow_pin=b['workflow'],isolated_root=rt.ISO_ROOT),now)
    stage('lane-admit')
    need(lane.admit(base,old,AT)==old)
    stage('native-original')
    native=proofs.original(item,AT)
    report('native-result',found=native is not None)
    need(native is not None and pin(native)==NATIVE)
    stage('local-exact-git-ports')
    with tempfile.TemporaryDirectory(prefix='des28-no-credit-') as tmp:
        target=Path(tmp)/'target.git'; work=Path(tmp)/'work.git'
        target.mkdir();work.mkdir()
        common=dict(HOME=tmp,PATH='/usr/bin:/bin',GIT_CONFIG_NOSYSTEM='1',
                    GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT='0',
                    GIT_AUTHOR_NAME='DES28 isolated',GIT_AUTHOR_EMAIL='diagnostic@example.invalid',
                    GIT_COMMITTER_NAME='DES28 isolated',GIT_COMMITTER_EMAIL='diagnostic@example.invalid')
        net=dict(common,GIT_ALLOW_PROTOCOL='https')
        local=dict(common,GIT_ALLOW_PROTOCOL='file')
        for d in (target,work):safe_git(d,['init','--bare','--template='],local)
        # Exact public read bootstrap only; all writer operations are file-only.
        for ref,commit in [('storage',STORAGE),('snapshot-output',OUTPUT)]:
            safe_git(target,['fetch','--depth=1','--no-tags',URL,commit],net)
            safe_git(target,['update-ref','refs/heads/'+ref,commit],local)
        def git(cwd,*args,data=None):
            need(Path(cwd).resolve()==work.resolve())
            if args[0] in ('fetch','ls-remote','push'):
                need(str(target) in args and URL not in args)
            return safe_git(cwd,list(args),local,data)
        s=rt.Port(GitFiles(work,str(target),git,'refs/heads/storage',(ms.STATE,ms.SNAPSHOT)),guard)
        o=rt.Port(GitFiles(work,str(target),git,'refs/heads/snapshot-output',(ms.SNAPSHOT,)),guard)
        need(s.current()==(STORAGE,files) and o.current()==(OUTPUT,{ms.SNAPSHOT:files[ms.SNAPSHOT]}))
        stage('lane-journal-local')
        h,outcome=lane.journal(s,o,AT,'resolve',item['origin']['authorization']['repository'],INTENT)
        newbase,resolved=ms.compatibility(s.current()[1])
        z=resolved['journal']['intents'][INTENT]['resolution']
        report('journal-result',held=outcome=='HOLD_ORIGINAL',conflict=bool(resolved['journal']['conflicts']),resolved=z is not None)
        need(h!=STORAGE and z is not None and z['native_pin']==NATIVE)
        stage('lane-adoption-local')
        adopted,status=lane.advance(newbase,resolved,AT)
        need(status=='QUALIFIED' and INTENT in adopted['adopted'])
        packed=ms.pack(newbase,adopted)
        _,projected,_,_=rt.read_runtime(packed)
        need(projected['metrics']['RELEASES']['value']==23 and len(ms.credit_rows(adopted))==1)
        need(all(projected['metrics'][k]==doc['metrics'][k] for k in doc['metrics'] if k!='RELEASES'))
        need(o.current()==(OUTPUT,{ms.SNAPSHOT:files[ms.SNAPSHOT]}))
        stage('remote-readback')
        guard()
    report('result',result='HOSTED_LOCAL_ADOPTION_PASS_NO_CREDIT',remote_writes=0,releases_local=23)

if __name__=='__main__':
    try:main()
    except Exception as exc:
        report('result',result='BLOCKED_NO_CREDIT',stage=STAGE,**fault(exc))
        sys.exit(1)
