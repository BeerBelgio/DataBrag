"""Read-only provider qualification seam; not installed consumer_state.
R1 checkpoint stays byte-identical. A candidate view is not a storage file,
not published output and not accepted by the installed DiGEST reader.
"""
from copy import deepcopy
from mc01_candidate import require, pin, utc
from mc01_milestones import project_metric, state_checked
from mc01_prod_runtime import read_runtime, SCHEMA
from operational_snapshot import _validate, parse
from snapshot_provider import encode, sha
from mc01_recovery import SNAPSHOT


def proposal(files, state):
    core, doc, meta, parts = read_runtime(files)
    require(meta is not None and meta['schema']==SCHEMA and not core['credits']['RELEASES'], 'R1 zero release checkpoint required')
    require(core['snapshot']==core['public_pin']==sha(files[SNAPSHOT]), 'pending output; recover first')
    state_checked(state)
    require(state['boundary']['historical_metric']==doc['metrics']['RELEASES'], 'historical metric drift')
    require(utc(doc['cutoff'])>=utc(state['boundary']['baseline']['cutoff']), 'requires fresh ordinary observation')
    require(all(utc(x['published_at'])<=utc(doc['cutoff']) for x in state['origins'].values()), 'origin beyond cutoff')
    result=deepcopy(doc);result['metrics']['RELEASES']=project_metric(state)
    raw=encode(result);_validate(parse(raw,sha(raw)),False,doc['policy'])
    require(all(result['metrics'][k]==doc['metrics'][k] for k in doc['metrics'] if k!='RELEASES'), 'other metric drift')
    return {'schema':'mc01-milestone-provider-preview/1','scope':'PREPARATION_ONLY_NO_CREDIT',
            'original_snapshot':core['snapshot'],'original_core_pin':pin(core),
            'milestone_state_pin':pin(state),'preview_snapshot_sha256':sha(raw)},raw
