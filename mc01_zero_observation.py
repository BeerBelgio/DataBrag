"""Fresh authentic zero-domain observation for private isolated shadow.
No private grant, seal, historical partitions, raw logs or raw REST persisted.
No projection, publication or write authority here. Only minimized public
Recovery state and complete graph evidence travel in the temporary artifact.
"""
from mc01_boundary_preparation import *
import tarfile, zipfile, shutil
from mc01_resume_preparation import PREPARED,SNAP,BOUNDARY
from mc01_prospective import require_marker_descendants
from mc01_adapters import acquire_graph
from mc01_candidate import Graph

RUN=49098370785
ARCHIVE='1ae43a8bfa804be16a954b699e120ac46b5e430fe5517fb7290f6371d53c24c3'
GRANT_START='2026-12-13T10:23:44Z'
GRANT_END='2026-12-20T09:04:21Z'
BASE_CODE='94e73b072c86f22ef6b13d21a42941e66826723f'
def main():
    e=os.environ
    require(e['GITHUB_REPOSITORY_ID']=='1471968926' and e['GITHUB_REF']=='refs/heads/echo/mc01-commits-zero-observation' and e['GITHUB_RUN_ATTEMPT']=='1','read-only workflow context')
    at=now();require(utc(GRANT_START)<=utc(at)<utc(GRANT_END),'observation window')
    a,standing=original_configuration(at);trust=checked(x2_trust(),TP)
    token=e['GH_TOKEN'];c=RecoveryCodec()
    with tempfile.TemporaryDirectory(prefix='mc01-input-') as tmp:
        root=Path(tmp);dl=root/'download';dl.mkdir()
        subprocess.run(['gh','run','download',str(RUN),'--repo','BeerBelgio/DataBrag','--name','mc01-commits-resume-minimized','--dir',str(dl)],check=True,timeout=60,stdout=subprocess.DEVNULL)
        archive=dl/'MC01-COMMITS-RESUME.tar.gz'
        require(hashlib.sha256(archive.read_bytes()).hexdigest()==ARCHIVE,'accepted resume bytes')
        priorpath=root/'prior';priorpath.mkdir()
        with tarfile.open(archive,'r:gz') as t:
            for n in ('checkpoint.json','snapshots/current.json'):
                path='raw/prepared/'+n
                f=t.extractfile(path);require(f is not None,'resume member')
                dst=priorpath/n;dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(f.read())
        previous={n:(priorpath/n).read_bytes() for n in (STATE,SNAPSHOT)}
    require(hashlib.sha256(previous[STATE]).hexdigest()==PREPARED and hashlib.sha256(previous[SNAPSHOT]).hexdigest()==SNAP,'accepted prepared state')
    prior=read_state(previous);doc=c.validate(previous[SNAPSHOT],prior['snapshot'])
    require(prior['authority']==AUTH and prior['standing']==STANDING and prior['public_head']==OUTPUT and not prior['credits']['COMMITS'] and doc['metrics']['MERGES']['value']==130,'checkpoint identity')
    with github_workspace('BeerBelgio/DataBrag',token) as (work,url,git):
        reader=GitFiles(work,url,git,'refs/heads/storage',(STATE,SNAPSHOT))
        out=GitFiles(work,url,git,'refs/heads/snapshot-output',(SNAPSHOT,))
        tip,files=reader.current();output,public=out.current()
        require(tip==STORAGE and output==OUTPUT and public[SNAPSHOT]==files[SNAPSHOT],'LIVE moved before observation')
        require(pin(read_state(files))==INPUT_PAYLOAD,'LIVE input payload')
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
        prepared=prepare(previous,seed,a,AUTH,legacy,None,catalog,at,standing=standing,signatures=sig,workflow=workflow)
        core=read_state(prepared);snapshot=c.validate(prepared[SNAPSHOT],core['snapshot'])
        require(all(core.get(k)==prior.get(k) for k in ('authority','standing','cutover','merge_boundary')) and core['credits']==prior['credits'],'legacy authority/credits changed')
        require(snapshot['metrics']['COMMITS']['mode']=='BASELINE_ONLY' and snapshot['metrics']['COMMITS']['value']==1370 and snapshot['metrics']==doc['metrics'],'no-credit observation drift')
        require(all(core['scopes'][r]['commit']['head']==v[3] for r,v in SOURCES.items()),'actual prepare did not reach all markers')
        # Reuse actual dynamic adapter and exhaustive graph acquisition;
        # empty domain must be observed at all four exact marker heads.
        rest=DynamicRest(trust,TP,budget=320,api_version='2022-11-28',live=True,token=lambda:token)
        graphs={}
        for r,v in sorted(SOURCES.items()):
            ad=BoundAdapter(rest,r)
            graph=acquire_graph(ad,v[3],expected_tip=core['scopes'][r]['commit']['head'])
            require_marker_descendants(graph)
            require(graph.start==graph.tip==v[3] and not graph.rows and graph.known=={v[3]},'new event before zero; HOLD')
            graphs[r]=dict(graph=graph.doc,pin=pin(graph.doc))
        # Verify current producer registry through accepted transport.
        raw=rest.bytes_at('BeerBelgio/Digital-EcoSystem',trust['central_ref'],'SYSTEM/RECOVERY-SOURCES.json')
        sources2,activation2,probe2=registry(raw)
        require(probe2==trust['sources'][DES]['workflow_id'] and set(sources2)==set(LOCATORS),'producer registry')
        for r,v in sorted(SOURCES.items()):
            require(BoundAdapter(rest,r).head()==v[3],'source moved')
        require(reader.head()==tip and out.head()==output,'LIVE moved')
        target=Path(e['RUNNER_TEMP'])/'mc01-zero-observation';target.mkdir(mode=0o700)
        for n,b in prepared.items():
            dest=target/'prepared'/n;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(b)
        # Exact already accepted source modules, for private application.
        paths=subprocess.check_output(['git','ls-tree','--name-only',BASE_CODE],text=True).splitlines()
        paths=[p for p in paths if p.endswith('.py') or p=='MC01-X2-source-pins.json']
        require('mc01_commits_activation.py' in paths and 'mc01_i4_state.py' in paths and 'mc01_recovery.py' in paths,'source inventory')
        # archive only named public modules, no .git or configuration
        subprocess.run(['git','archive','--format=tar.gz','--output='+str(target/'accepted-code.tar.gz'),BASE_CODE,*paths],check=True,timeout=60)
        codehash=hashlib.sha256((target/'accepted-code.tar.gz').read_bytes()).hexdigest()
        receipt=dict(schema='mc01-zero-observation/1',scope='AUTHENTIC_OBSERVATION_ONLY',at=at,storage=tip,output=output,boundary=BOUNDARY,
                     input_checkpoint=PREPARED,input_snapshot=SNAP,prepared_checkpoint=hashlib.sha256(prepared[STATE]).hexdigest(),prepared_snapshot=core['snapshot'],
                     legacy={k:core[k] for k in ('authority','standing','cutover','merge_boundary')},graphs=graphs,metrics={n:[x['value'],x['mode']] for n,x in snapshot['metrics'].items()},
                     legacy_requests=legacy.requests,native_requests=rest.requests,original_frontier_log_reads=0,signature_requests=sig.requests,
                     producer_registry_sha256=hashlib.sha256(raw).hexdigest(),code=BASE_CODE,code_archive_sha256=codehash,production_credits=0,projection='NOT_RUN')
        (target/'OBSERVATION.json').write_bytes(encode(receipt))
        emit('MC01_ZERO_OBSERVATION_RESULT',dict(receipt=receipt,receipt_sha256=pin(receipt),status='PASS'))
if __name__=='__main__':main()
