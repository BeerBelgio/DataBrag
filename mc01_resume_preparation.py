"""Reproduce the exact accepted no-credit state; export only minimized
Recovery bytes and public Git objects. No marker requalification, grant,
shadow, publication, private seal, authority bytes or network write.
The artifact is a temporary delivery carrier, not a new storage service.
"""
from mc01_boundary_preparation import *
import shutil,tarfile

ACCEPTED_AT='2026-12-13T09:56:49Z'
PREPARED='5ee73217e7d1152d716d7a883cae0c897650f2c611fbba6e949124b01f46976f'
SNAP='51b594ae410475363e0114cf8901ce2b294d6a77481074ca50f388b2395f1e12'
BOUNDARY='f58c864f1b661ab3600308569b5fda922ae0f805ae573747933ee57fd5f5cd0a'
PREP_RECEIPT='72559a0b50c0ef2649eb62daf12646728d08f8ec5860838f38068706dd8f6aff'
def persist(root,files,prepared,public_work,public_head):
    """Separate local work and bare stores, exact public output anchor.
    Original input bytes retained with the accepted prepared bytes.
    No token or configuration documents are copied.
    """
    root=Path(root).resolve()
    store=root/'storage.git';work=root/'work.git';output=root/'output.git'
    require(not any(p.exists() for p in (store,work,output)),'fresh custody required')
    store.mkdir();work.mkdir();output.mkdir()
    g=lambda cwd,*args,data=None:local_git(root,cwd,*args,data=data)
    for p in (store,work,output):g(p,'init','--bare','--template=')
    # Copy only object files and the shallow boundary from the temporary
    # read-only public output workspace, never its config or credentials.
    source=Path(public_work)
    require(source.is_dir() and not source.is_symlink(),'public objects')
    require(not any(x.is_symlink() for x in (source/'objects').rglob('*')),'public object symlink')
    shutil.copytree(source/'objects',output/'objects',dirs_exist_ok=True)
    if (source/'shallow').is_file():shutil.copyfile(source/'shallow',output/'shallow')
    g(output,'update-ref','refs/heads/snapshot-output',public_head)
    s=GitFiles(work,str(store),g,'refs/heads/mc01-isolated',(STATE,SNAPSHOT))
    initial=s.save(None,files);head=s.save(initial,prepared)
    require(s.current()==(head,prepared) and s.read(initial)==files,'durable local CAS')
    require(g(output,'rev-parse','refs/heads/snapshot-output').decode().strip()==public_head
            and g(output,'show',public_head+':'+SNAPSHOT)==files[SNAPSHOT],'exact local output anchor')
    return initial,head
def verify_restored(root,initial,head,public_head,files,prepared):
    root=Path(root).resolve();work=root/'verify.git';work.mkdir()
    g=lambda cwd,*args,data=None:local_git(root,cwd,*args,data=data)
    g(work,'init','--bare','--template=')
    s=GitFiles(work,str(root/'storage.git'),g,'refs/heads/mc01-isolated',(STATE,SNAPSHOT))
    o=GitFiles(work,str(root/'output.git'),g,'refs/heads/snapshot-output',(SNAPSHOT,))
    require(s.current()==(head,prepared) and s.read(initial)==files,'fresh-workspace restored storage')
    require(o.current()==(public_head,{SNAPSHOT:files[SNAPSHOT]}),'fresh-workspace restored public anchor')
    return True
def main():
    e=os.environ;require(e['GITHUB_REPOSITORY_ID']=='1471968926' and e['GITHUB_REF']=='refs/heads/echo/mc01-commits-resume' and e['GITHUB_RUN_ATTEMPT']=='1','read-only workflow context')
    require(utc(APPROVED)<=utc(now())<utc(EXPIRES),'scope time');at=ACCEPTED_AT
    a,standing=original_configuration(at);checked(x2_trust(),TP)
    token=e['GH_TOKEN'];c=RecoveryCodec()
    # Read source refs and last-good production checkpoint; no remote save.
    with github_workspace('BeerBelgio/DataBrag',token) as (work,url,git):
        reader=GitFiles(work,url,git,'refs/heads/storage',(STATE,SNAPSHOT))
        out=GitFiles(work,url,git,'refs/heads/snapshot-output',(SNAPSHOT,))
        tip,files=reader.current();output,public=out.current()
        require(tip==STORAGE and output==OUTPUT and public[SNAPSHOT]==files[SNAPSHOT],'LIVE moved before preparation')
        prior=read_state(files);doc=c.validate(files[SNAPSHOT],prior['snapshot'])
        require(pin(prior)==INPUT_PAYLOAD and prior['authority']==AUTH and prior['standing']==STANDING and prior['public_head']==OUTPUT and not prior['credits']['COMMITS'] and doc['metrics']['MERGES']['value']==130,'checkpoint identity')
        seed=load_seed(work,url,git)
        directory=Path(e['RECOVERY_DES_DIRECTORY']).resolve()
        head,catalog=load_catalog(directory,a['des_head'],git,token)
        require(head==SOURCES[DES][3],'exact catalogue frontier')
        sources,activation,probe=registry(git(directory,'show',a['des_head']+':SYSTEM/RECOVERY-SOURCES.json'))
        require({rid:(x['locator'],tuple(x['kinds']),x['pages']) for rid,x in sources.items()}=={rid:(locator,ALLOWED[rid],PAGES_WORKFLOWS.get(rid)) for rid,(locator,_) in DES_REGISTRY_CANDIDATE.items()},'legacy registry')
        def blob(ref,path):
            from memory import Blocked
            try:return git(directory,'show',ref+':'+path)
            except Blocked:return None
        workflow=GitHubProofs(sources,activation,probe,blob,pin=a['des_head'])
        legacy=Rest(list(LOCATORS.values()),budget=180,api_version='2022-11-28',live=True,token=lambda:token,max_bytes=8*1024*1024,min_remaining=100)
        sig=GitHubSignatures(token)
        prepared=prepare(files,seed,a,AUTH,legacy,None,catalog,at,standing=standing,signatures=sig,workflow=workflow)
        core=read_state(prepared);snapshot=c.validate(prepared[SNAPSHOT],core['snapshot'])
        require(all(core.get(k)==prior.get(k) for k in ('authority','standing','cutover','merge_boundary')) and core['credits']==prior['credits'],'legacy authority/credits changed')
        require(snapshot['metrics']['COMMITS']['mode']=='BASELINE_ONLY' and snapshot['metrics']['COMMITS']['value']==1370 and all(snapshot['metrics'][n]['value']==doc['metrics'][n]['value'] for n in doc['metrics']),'boundary preparation cannot count')
        require(all(core['scopes'][r]['commit']['head']==v[3] for r,v in SOURCES.items()),'actual prepare did not reach all markers')
        # Reproduction uses the original accepted clock, never presented as
        # a new observation. Any current data drift is HOLD, not a rewrite.
        require(hashlib.sha256(prepared[STATE]).hexdigest()==PREPARED and core['snapshot']==SNAP,'accepted prepared bytes differ; forward-only DES review')
        require(reader.head()==tip and out.head()==output,'LIVE moved')
        for r,v in SOURCES.items():
            from adapters import Adapter
            require(Adapter(legacy,r,LOCATORS[r]).head()==v[3],'source moved')
        target=Path(e['RUNNER_TEMP'])/'mc01-resume'
        target.mkdir(mode=0o700)
        with github_workspace('BeerBelgio/DataBrag',token) as (pw,pu,pg):
            public_reader=GitFiles(pw,pu,pg,'refs/heads/snapshot-output',(SNAPSHOT,))
            require(public_reader.read(OUTPUT)==public and public_reader.head()==OUTPUT,'exact public output readback')
            with tempfile.TemporaryDirectory(prefix='mc01-durable-') as tmp:
                root=Path(tmp).resolve();initial,head=persist(root,files,prepared,pw,OUTPUT)
                raw=root/'raw';raw.mkdir()
                for name,pair in [('initial',files),('prepared',prepared)]:
                    folder=raw/name;folder.mkdir()
                    for path,content in pair.items():
                        dst=folder/path;dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(content)
                receipt=dict(schema='mc01-resume-material/1',scope='AUTHENTIC_PREPARATION_NO_CREDIT',boundary=BOUNDARY,accepted_preparation=PREP_RECEIPT,
                             input_storage=STORAGE,input_output=OUTPUT,accepted_at=ACCEPTED_AT,initial=initial,prepared=head,
                             input_payload=INPUT_PAYLOAD,checkpoint_sha256=PREPARED,snapshot_sha256=SNAP,legacy={k:core[k] for k in ('authority','standing','cutover','merge_boundary')},
                             heads={r:core['scopes'][r]['commit']['head'] for r in SOURCES},metrics={n:[x['value'],x['mode']] for n,x in snapshot['metrics'].items()},
                             requests=legacy.requests,original_frontier_log_reads=0,production_credits=0,grant='NOT_APPROVED',shadow='NOT_RUN')
                (root/'RESUME-RECEIPT.json').write_bytes(encode(receipt))
                # Archive only explicit folders; exclude read workspaces,
                # credentials, original authority, seal and raw logs.
                archive=target/'MC01-COMMITS-RESUME.tar.gz'
                with tarfile.open(archive,'w:gz') as tar:
                    for name in ('storage.git','output.git','raw','RESUME-RECEIPT.json'):tar.add(root/name,arcname=name)
                with tempfile.TemporaryDirectory(prefix='mc01-restore-') as tmp2:
                    restored=Path(tmp2)
                    with tarfile.open(archive,'r:gz') as tar:tar.extractall(restored,filter='data')
                    require((restored/'RESUME-RECEIPT.json').read_bytes()==encode(receipt),'restore receipt')
                    verify_restored(restored,initial,head,OUTPUT,files,prepared)
                require(reader.head()==tip and out.head()==output,'LIVE moved before delivery')
                emit('MC01_RESUME_RESULT',dict(receipt=receipt,receipt_sha256=pin(receipt),archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),archive_bytes=archive.stat().st_size,restore='PASS',status='PASS'))
if __name__=='__main__':main()
