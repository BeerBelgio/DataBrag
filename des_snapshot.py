"""DES-specific synthetic policy fixture; not C0 operational authority.

Reuse the C0 separation of source identity, semantic qualification, scope,
baseline, occurrence identity and adoption. No automatic real attribution.
The fixed example exercises FULL, BASELINE_DELTA, BASELINE_ONLY and UNKNOWN.
"""
from fixture import A,B,C,D,OLD,T0,T1
from memory import digest, instant, require
from snapshot_provider import POLICY,SCHEMA

PROJECTS=[{'id':'demo-alpha','state':'ACTIVE','collaboration':None},
          {'id':'demo-beta','state':'HOLD','collaboration':False}]
ACTIVITIES=('demo-activity-a',)
# Fictional independent decisions, NOT inferred from author or GitHub success.
COMMIT_DECISIONS={A:'ELIGIBLE',B:'ELIGIBLE',C:'MAINTENANCE',D:'MAINTENANCE'}
RELEASE_DECISIONS={'1':OLD,'2':T1}

def metric(value,mode,basis,evidence,baseline=None,delta=None):
    return {'value':value,'mode':mode,'basis':basis,
            'quality':{'FULL':'QUALIFIED_SCOPE','BASELINE_DELTA':'QUALIFIED_DISJOINT_DELTA','BASELINE_ONLY':'FROZEN','UNKNOWN':'NOT_AVAILABLE'}[mode],
            'baseline':baseline,'delta':delta,'evidence_sha256':digest(evidence)}

def baseline(basis,value):
    return {'id':'demo-baseline-'+basis.removeprefix('demo-'),'scope':basis,
            'value':value,'cutoff':T0,'policy':POLICY}

def frozen(basis,value):
    b=baseline(basis,value)
    return metric(value,'BASELINE_ONLY',basis,b,baseline=b)

def unique_count(keys):
    return len(set(keys))

def release_delta(rows,b,cutoff,*,boundary_proven=False):
    """Fictional complete baseline-through-cutoff and immutable occurrence proof.
    No inference of such completeness from REST enumeration or timestamp alone.
    """
    require(boundary_proven is True,'disjoint boundary not qualified')
    require(b==baseline('demo-release-scope',4),'wrong synthetic baseline')
    require(instant(cutoff)>=instant(b['cutoff']),'baseline cutoff')
    require(set(rows)=={rid for rid,at in RELEASE_DECISIONS.items() if instant(at)<=instant(cutoff)},'synthetic release coverage missing or extra')
    keys=set()
    for rid,row in rows.items():
        require(rid in RELEASE_DECISIONS and row['draft'] is False and row['prerelease'] is False,'unqualified release')
        at=RELEASE_DECISIONS[rid]
        require(row['published_at']==at and instant(at)<=instant(cutoff),'release evidence mismatch')
        if instant(at)>instant(b['cutoff']):
            keys.add(('101','release',rid))
    return metric(b['value']+len(keys),'BASELINE_DELTA',b['scope'],
                  {'baseline':b,'delta_keys':sorted(keys)},baseline=b,delta=len(keys))

def aggregate(facts,scopes,cutoff):
    require(set(facts)=={'repository','commit','pr','release','run'} and set(facts['repository'])=={'101'},'fixture scope')
    commits=set()
    for rid in facts['commit']:
        require(rid in COMMIT_DECISIONS,'unqualified commit')
        if COMMIT_DECISIONS[rid]=='ELIGIBLE':
            commits.add(('101','commit',rid))
    metrics={
        'COMMITS':metric(unique_count(commits),'FULL','demo-main-scope',sorted(commits)),
        'RELEASES':release_delta(facts['release'],baseline('demo-release-scope',4),cutoff,boundary_proven=True),
        'MERGES':frozen('demo-merge-scope',3),
        'BUILDS':frozen('demo-build-scope',7),
        'REVISIONS':frozen('demo-revision-scope',2),
        'TEST SESSIONS':metric(None,'UNKNOWN','demo-test-scope',[]),
        'PROJECTS':metric(unique_count(p['id'] for p in PROJECTS),'FULL','demo-project-scope',PROJECTS),
        'ACTIVITIES':metric(unique_count(ACTIVITIES),'FULL','demo-activity-scope',sorted(set(ACTIVITIES))),
    }
    # PR and run are observed support only: neither can change the frozen metrics.
    return {'schema':SCHEMA,'synthetic':True,'policy':POLICY,'cutoff':cutoff,
            'sources':scopes,'metrics':metrics,'projects':PROJECTS}
