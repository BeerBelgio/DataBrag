"""Plan on trusted main. Execute one fixed synthetic recipe under an external owner pin."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from threading import Barrier
import hmac
import os
import re
import sys

from fc08_github_writer import REF, URL, WORKFLOW, RefRejected, workspace
from memory import Blocked, require
from operational_snapshot import decode
from snapshot_output import _Writer
from snapshot_provider import encode, sha

PINS = {
    'seed': '429e0dc6e4cd39cf23fceb7474a33beccf039c441e68cb5c5111fa14093f7f28',
    'advance': '1a33df92d1480a3a061f155b8120424a6399784fcc73becfda3d2e13cdb9707c',
    'sibling': '6cae117f447ce3590ab1e14028e43dd5edd9ab0587271809cf96264733cef3d4',
}


def decision(env):
    head = env.get('GITHUB_SHA','')
    run = env.get('GITHUB_RUN_ID','')
    require(env.get('GITHUB_REPOSITORY')=='BeerBelgio/DataBrag' and
            env.get('GITHUB_EVENT_NAME')=='workflow_dispatch' and env.get('GITHUB_REF')=='refs/heads/main' and
            env.get('GITHUB_RUN_ATTEMPT')=='1' and env.get('GITHUB_WORKFLOW_REF')==WORKFLOW and
            re.fullmatch('[a-f0-9]{40}',head) and env.get('GITHUB_WORKFLOW_SHA')==head and
            re.fullmatch('[1-9][0-9]*',run),'trusted main dispatch required')
    return encode(dict(operation='FC08-SYNTHETIC-WRITER-TRIAL',recipe='seed-noop-negative-sibling-race-v1',
                       remote=URL,ref=REF,initial_head=None,fixtures=PINS,workflow=WORKFLOW,
                       workflow_sha=head,run_id=run,attempt=1,delete=False))


def fixtures():
    root=Path(__file__).resolve().parent/'fixtures'/'fc08-writer'
    data={}
    for name,pin in PINS.items():
        raw=(root/(name+'.synthetic.json')).read_bytes()
        decode(raw,pin)
        data[name]=raw
    return data


def must_reject(call,reason):
    try:
        call()
    except Blocked as exc:
        require(str(exc)==reason,'unexpected negative-test outcome')
        return
    raise Blocked('negative test accepted')


def exercise(open_workspace,address,data):
    with ExitStack() as stack:
        work,git=stack.enter_context(open_workspace())
        writer=_Writer(REF,git)
        seed=data['seed']
        pin=PINS['seed']
        require(writer.ref(work,address) is None,'test ref already exists')
        parent=writer.prepare(work,address,None,None,seed,pin)
        require(writer.publish(work,address,None,parent,None,seed,pin)=='UPDATED','seed')
        require(writer.read(work,address,parent,pin)[0]==seed,'seed readback')
        require(writer.publish(work,address,parent,None,pin,seed,pin)=='NOOP','NOOP')
        must_reject(lambda:writer.prepare(work,address,None,None,seed,pin),'stale expected head')
        first=writer.prepare(work,address,parent,pin,data['advance'],PINS['advance'])
        must_reject(lambda:writer.publish(work,address,parent,first,pin,data['sibling'],PINS['sibling']),
                    'candidate substitution')
        require(writer.ref(work,address)==parent and writer.read(work,address,parent,pin)[0]==seed,'last-good')
        barrier=Barrier(2,timeout=45)
        def contender(name):
            with open_workspace(before_push=barrier.wait) as (cwd,run):
                w=_Writer(REF,run)
                oid=w.prepare(cwd,address,parent,pin,data[name],PINS[name])
                try:
                    flag=w.publish(cwd,address,parent,oid,pin,data[name],PINS[name])
                except RefRejected:
                    flag='SIBLING_REJECTED'
                return name,oid,flag
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(contender,('advance','sibling')))
        require(sorted(flag for _,_,flag in outcomes)==['SIBLING_REJECTED','UPDATED'],'ambiguous race')
        name,tip,_=next(item for item in outcomes if item[2]=='UPDATED')
        require(writer.read(work,address,tip,PINS[name])[0]==data[name],'final readback')
        require(git(work,'rev-list','--parents','-n','1',tip).decode().split()==[tip,parent],'final parent')
        require(writer.ref(work,address)==tip,'final tip changed')
        return dict(seed=parent,test_tip=tip,winner=name,readback_sha256=PINS[name],
                    noop='PASS',stale='REJECTED',substitution='REJECTED',race='ONE_WINNER',deletion=False)


def main(mode):
    raw=decision(os.environ)
    data=fixtures()
    if mode=='plan':
        print(raw.decode().strip())
        print('SHA-256',sha(raw))
        return
    require(mode=='execute' and hmac.compare_digest(os.environ.get('FC08_OWNER_GO_SHA256',''),sha(raw)),
            'owner approval for this exact run required')
    def opened(before_push=None):
        return workspace(lambda:os.environ['FC08_JOB_TOKEN'],before_push)
    print(encode(exercise(opened,URL,data)).decode().strip())


if __name__=='__main__':
    main(sys.argv[1])
