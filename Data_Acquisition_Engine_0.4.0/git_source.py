"""Real local Git, synthetic repos only. No remote Git calls; no authenticated actor inference."""
import subprocess, os
from memory import require,validate_resource

def env():return dict(os.environ,GIT_NO_LAZY_FETCH='1',GIT_OPTIONAL_LOCKS='0')
def git(root,*args):
    return subprocess.run(['git','-C',str(root),*args],check=True,capture_output=True,text=True,timeout=15,env=env()).stdout.strip()
def collect(root,old_head,new_head,until):
    validate_resource('commit',new_head)
    require(git(root,'rev-parse','--is-shallow-repository')=='false','shallow history; cannot verify membership')
    require(git(root,'rev-parse',new_head+'^{commit}')==new_head,'invalid new head')
    if old_head:
        validate_resource('commit',old_head)
        require(git(root,'rev-parse',old_head+'^{commit}')==old_head,'missing old head')
    status=0 if not old_head else subprocess.run(['git','-C',str(root),'merge-base','--is-ancestor',old_head,new_head],capture_output=True,timeout=15,env=env()).returncode
    require(status in (0,1),'ancestry check failed')
    ancestor=status==0
    # Fast-forward: enumerate new reachability, not commit dates. Non-FF: reconcile full scope.
    complete=not old_head or not ancestor
    args=['rev-list',new_head]+([] if complete else ['^'+old_head])
    hashes=git(root,*args).splitlines()
    rows=[]
    for sha in hashes:
        parents=git(root,'show','-s','--format=%P',sha).split()
        commit_date=git(root,'show','-s','--format=%cI',sha)
        rows.append({'id':sha,'payload':{'sha':sha,'parents':parents,'git_committer_date':commit_date,
                                        'authenticated_actor':'UNKNOWN'},'source_at':None,
                     'evidence':{'ref':'local-git:'+sha,'quality':'GIT_OBJECT_ONLY'}})
    return {'rows':rows,'complete':complete,'enumeration_verified':complete,'anchor':new_head,
            'mode':'FULL_RECONCILE' if complete else 'INCREMENTAL'}
