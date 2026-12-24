"""Graph-bound MERGES domain and projection, on isolated public-seed peers."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from copy import deepcopy

from fixture import A, B, commit, pr
from memory import Blocked
from recovery_git import GitFiles
from recovery_intake import shadow_cycle
from recovery_operational import (HISTORY, SNAPSHOT, STATE_PATH, authority, group,
                                  merge_domain)
from recovery_standing import grant, OWNER, RULES
from recovery_workflow import GitHubProofs
from snapshot_provider import encode, sha
from test_recovery_operational import AT, LATER, Sources, approved, bare

DES = '1478953693'
C, D, E, F = 'c'*40, 'd'*40, 'e'*40, 'f'*40
EXP = '2026-12-11T00:00:00Z'


def merged(native, number, base, head, merge, at=LATER):
    return pr(native, at, number=number, merged_at=at, merged=True, state='closed',
              closed_at=at, merge_commit_sha=merge, user={'id': OWNER},
              merged_by={'id': OWNER}, base={'ref':'main','sha':base,'repo':{'id':int(DES)}},
              head={'sha':head,'repo':{'id':int(DES)}})


def proof(row):
    return sha(encode([str(row['id']), row['number'], row['base']['sha'], row['head']['sha'],
                       row['merge_commit_sha'], row['merged_at']]))


class Graph:
    base = '/repos/fixture/des'

    def __init__(self, rows):
        self.rows = rows

    def pages(self, *args, **kwargs):
        return self.rows, dict(base_commit={'sha': B}, merge_base_commit={'sha': B},
                               status='ahead', behind_by=0, ahead_by=len(self.rows),
                               total_commits=len(self.rows))


class Domain(unittest.TestCase):
    def setUp(self):
        self.old = merged(1, 1, A, C, B, AT)
        self.bridge = merged(2, 2, B, C, D)
        self.new = merged(3, 3, D, E, F)
        self.boundary = dict(schema='des-merges-boundary/1', frontier=B, start=D,
                             historical={'1':proof(self.old), '2':proof(self.bridge)})
        self.graph = Graph([commit(D, [B,C]), commit(E,[D]), commit(F,[D,E])])

    def test_graph_scope_and_pr_opened_before_frontier(self):
        self.new['created_at'] = '2026-11-01T00:00:00Z'
        self.assertEqual(merge_domain(self.graph, self.boundary, F,
                                     [self.old,self.bridge,self.new]), {'3'})
        self.assertEqual(merge_domain(Graph([commit(D,[B,C])]), self.boundary, D,
                                     [self.old,self.bridge]), set())

    def test_incomplete_or_mutated_or_side_branch_blocked(self):
        for rows, graph in (([self.old,self.bridge], self.graph),
                            ([self.old,self.new], self.graph),
                            ([self.old,self.bridge,self.new,self.new], self.graph),
                            ([self.old,self.bridge,dict(self.new, merge_commit_sha=E)],self.graph),
                            ([dict(self.old, merged_at=LATER),self.bridge,self.new],self.graph),
                            ([self.old,self.bridge,self.new], Graph([commit(F,[D,E])]))):
            with self.subTest(rows=len(rows), graph=len(graph.rows)):
                with self.assertRaises(Blocked):
                    merge_domain(graph,self.boundary,F,rows)


class BoundaryProjection(unittest.TestCase):
    def setUp(self):
        self.seed = Path(os.environ['RECOVERY_SEED_FILE']).read_bytes()
        original, _, self.catalog = approved(self.seed)
        self.peer = Sources()
        self.old = merged(91,91,A,C,B,AT)
        self.peer.des.prs = [self.old]
        # Only the MERGES lane has an approved boundary; all five peers frozen.
        bounds = {name:dict(proof=None, represented=bound['represented'], covered=[])
                  for name,bound in original['bounds'].items()}
        self.boundary = dict(schema='des-merges-boundary/1',frontier=B,start=B,
                             historical={'91':proof(self.old)})
        bounds['MERGES']['proof'] = sha(encode(self.boundary))
        doc = dict(original, bounds=bounds, decisions=[], local=[], merge_boundary=self.boundary)
        raw = encode(doc)
        self.pin = sha(raw)
        self.a = authority(raw,self.pin)
        self.rules = self.grant(AT)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.remote = bare(root,'remote')
        self.root = root
        self.store = self.workspace('work')
        self.proofs = True
        self.calls = []
        self.workflow = GitHubProofs({},None,None,None)
        self.workflow.pull = self.pull
        self.workflow.merge = self.merge

    def workspace(self,name):
        from snapshot_output import git
        return GitFiles(bare(self.root,name),str(self.remote),git,
                        'refs/heads/isolated',(STATE_PATH,SNAPSHOT))

    def grant(self, at):
        raw = encode(dict(schema=RULES,migration=self.pin,owner=OWNER,
                          valid_from=at,expires=EXP,sources={DES:['merge']},keys={}))
        return grant(raw,sha(raw),self.pin,at),sha(raw)

    def pull(self,adapter,row,head):
        self.calls.append(row['id'])
        return row, dict(repository=DES,pr=str(row['id']),number=row['number'],
                         head=row['head']['sha'],merge=row['merge_commit_sha'],
                         execution='AMBIGUOUS',accepted_by_owner=True)

    def merge(self,adapter,row,head):
        if not self.proofs:
            return None
        return dict(merge=dict(execution='OWNER_DELEGATED',at=row['merged_at']),receipt='fixture')

    def cycle(self, at, *, store=None, workflow=True):
        return shadow_cycle(store or self.store,self.seed,self.a,self.pin,self.peer.rest(),None,
                            self.catalog,at,standing=self.rules,signatures=lambda *_:None,
                            workflow=self.workflow if workflow else None)

    def add(self):
        new = merged(92,92,B,C,D)
        self.peer.des.prs.append(new)
        rows = [commit(C,[B]),commit(D,[B,C])]
        self.peer.des.head = D
        self.peer.des.commits = list(reversed(rows)) + self.peer.des.commits
        self.peer.des.compare = (dict(status='ahead',ahead_by=2,total_commits=2,behind_by=0,
                                      base_commit={'sha':B},merge_base_commit={'sha':B}),rows)
        return new

    def test_positive_zero_increment_and_replay(self):
        first,raw,state = self.cycle(AT)
        self.assertEqual((json.loads(raw)['metrics']['MERGES']['mode'],
                          json.loads(raw)['metrics']['MERGES']['value']),('BASELINE_DELTA',119))
        self.assertEqual(state['merge_boundary'],sha(encode(self.boundary)))
        self.assertEqual(self.calls,[])
        self.add()
        fresh = self.workspace('fresh')
        after,raw,state = self.cycle(LATER,store=fresh)
        self.assertNotEqual(first,after)
        self.assertEqual(json.loads(raw)['metrics']['MERGES']['value'],120)
        self.assertEqual(len(state['credits']['MERGES']),1)
        for name in HISTORY:
            if name != 'MERGES':
                self.assertEqual(json.loads(raw)['metrics'][name]['mode'],'BASELINE_ONLY')
        self.assertEqual(self.cycle(LATER,store=fresh)[0],after)
        self.assertEqual(self.calls,[92])

    def test_parallel_topics_keep_last_good_without_partial_credit(self):
        self.cycle(AT)
        self.add()
        self.peer.des.prs.append(merged(93,93,B,E,F))
        rows = [commit(C,[B]),commit(D,[B,C]),commit(E,[B]),commit(F,[D,E])]
        self.peer.des.head = F
        self.peer.des.commits = list(reversed(rows[2:])) + self.peer.des.commits
        self.peer.des.compare = (dict(status='ahead',ahead_by=4,total_commits=4,behind_by=0,
                                      base_commit={'sha':B},merge_base_commit={'sha':B}),rows)
        after,raw,state = self.cycle(LATER)
        self.assertEqual(json.loads(raw)['metrics']['MERGES']['value'],119)
        self.assertEqual(state['credits']['MERGES'],{})
        self.assertEqual(self.calls,[92])
        self.assertEqual(self.cycle(LATER)[0],after)

    def test_missing_evidence_and_no_route_hold_frozen(self):
        self.add()
        self.proofs = False
        _,raw,state = self.cycle(LATER)
        self.assertEqual(json.loads(raw)['metrics']['MERGES']['mode'],'BASELINE_ONLY')
        self.assertEqual(state['review']['MERGES'],1)
        self.assertFalse(state['credits']['MERGES'])

    def test_inactive_evidence_route_cannot_assert_zero(self):
        _,raw,state = self.cycle(AT,workflow=False)
        self.assertEqual(json.loads(raw)['metrics']['MERGES']['mode'],'BASELINE_ONLY')
        self.assertFalse(state['credits']['MERGES'])

    def test_outside_grant_and_pending_last_good(self):
        first,raw,_ = self.cycle(AT)
        self.add()
        self.rules = self.grant('2026-12-10T02:00:00Z')
        self.calls.clear()
        _,snapshot,state = self.cycle('2026-12-10T02:00:00Z')
        self.assertEqual(self.calls,[])
        self.assertEqual(state['review']['MERGES'],1)
        self.assertEqual(state['credits']['MERGES'],{})
        self.assertEqual(json.loads(snapshot)['metrics']['MERGES'],json.loads(raw)['metrics']['MERGES'])

    def test_composed_original_ag03_verifier(self):
        from test_recovery_workflow import merge_inputs, Evidence
        from recovery_workflow import merge_qualification
        self.cycle(AT)
        self.add()
        args,data = merge_inputs()
        args[0]['base']['sha'] = B
        self.peer.des.prs[-1] = args[0]
        self.workflow.merge = lambda adapter,row,head: (
            dict(merge=result,receipt=encode(args[2]).decode().strip()) if
            (result:=Evidence().assert_merge(args,data)) else None)
        args[1]['commit']['verification']['verified'] = False
        _,raw,state = self.cycle(LATER)
        self.assertFalse(state['credits']['MERGES'])
        args[1]['commit']['verification']['verified'] = True
        _,raw,state = self.cycle('2026-12-10T02:00:00Z')
        self.assertEqual(json.loads(raw)['metrics']['MERGES']['value'],120)
        self.assertEqual(len(state['workflow_evidence']['decisions']),1)

    def test_authority_binding_and_boundary_removal(self):
        self.cycle(AT)
        changed = deepcopy(self.a)
        changed['merge_boundary']['start'] = C
        raw = encode(changed)
        with self.assertRaisesRegex(Blocked,'boundary proof'):
            authority(raw,sha(raw))
        del changed['merge_boundary']
        raw = encode(changed)
        altered = authority(raw,sha(raw))
        with self.assertRaisesRegex(Blocked,'boundary changed'):
            shadow_cycle(self.store,self.seed,altered,sha(raw),self.peer.rest(),None,self.catalog,LATER)



class RealCheckpointRestore(unittest.TestCase):
    """Exact immutable public checkpoint, isolated writer and PR-only replay.

    Other acquisition scopes are restored without fresh observations so this
    test does not claim a real hosted acquisition or unrelated qualifications.
    """
    def test_existing_checkpoint_and_twelve_historical_facts(self):
        from unittest.mock import patch
        from recovery_operational import read_state, github_facts, FC08_PIN
        from snapshot_output import git
        root = Path(os.environ['RECOVERY_CHECKPOINT_DIR'])
        original = {name:(root/name).read_bytes() for name in (STATE_PATH,SNAPSHOT)}
        previous = read_state(original)
        self.assertEqual(previous['authority'],'44f5352768e1c81f05b979d308d20cbcb3af8a4e5e0afb09957c4e0904fcb38c')
        self.assertEqual(previous['snapshot'],'f8e68d4310250585b95f9e27ee2a9e33f1feb047d1bd7ed6ef4c2aa351a7a2a0')
        inventory = [
            [5581329374,1,"3bda2bb8189afa16f28c29019185644047a32e73","0ac975c5d42fe151e76e709f288b7045a15a0e2d","86208edde003899787c036b1e4539071aa5a1258","2026-12-01T07:47:26Z"],
            [5583492382,2,"86208edde003899787c036b1e4539071aa5a1258","ceb524c474a682901ed2bb18b995c7bda6894fcb","1ee946940b76fcd73dfe699918479fb81cf68118","2026-12-01T10:13:12Z"],
            [5583659955,3,"1ee946940b76fcd73dfe699918479fb81cf68118","0c12d938cbe5f2a5ae82cf5642876fe6c1a53b86","fc0271405f6906229e9a2b6b1ca1b6921580fcf2","2026-12-01T10:21:30Z"],
            [5583869864,4,"fc0271405f6906229e9a2b6b1ca1b6921580fcf2","f35b82aacc9bfa188d5e3b12791f3539b90f3d90","edf756392672681e1dfbdd47c52c452ab06a9a05","2026-12-01T10:34:30Z"],
            [5583989662,5,"edf756392672681e1dfbdd47c52c452ab06a9a05","b56f3398ea6ede94d27afd0ddfcc640074296fe8","af283f91e5cc79d65a5a9d6be72deaf636bc1309","2026-12-01T10:41:26Z"],
            [5584323927,7,"af283f91e5cc79d65a5a9d6be72deaf636bc1309","97c6d886b96131a426c14ae053a643d93af0c84e","96829eb679768ca219ec3be127faf20d59a4d153","2026-12-01T11:04:15Z"],
            [5584480294,8,"96829eb679768ca219ec3be127faf20d59a4d153","55c199dd0400fd376106c66000fff352e4c8cc45","db7980dc5ef51f08f181a76caa5ed21b4c1abdab","2026-12-01T11:24:10Z"],
            [5587482869,9,"db7980dc5ef51f08f181a76caa5ed21b4c1abdab","96bf83b5cc11d4fd5a02e1105787521b557a7d0e","c338ecceeb661feef5ad93cfcfdcbe66b9767c25","2026-12-01T14:26:40Z"],
            [5589232091,10,"c338ecceeb661feef5ad93cfcfdcbe66b9767c25","a3686279064c00abfe67f6c699a22f09e41fed4e","592e1607ee8b986e1dedcedacf3d039459927c1c","2026-12-01T15:53:22Z"],
            [5589751587,11,"298cdd10cde9a5485b43029c7e764b09e0eff56a","1e6994e3ed6666bcf181d8dfbeba59d5d4902a4b","8c4daa1d721b04fbb5680f4ed65e38d56025ab77","2026-12-08T09:55:46Z"],
            [5611845851,12,"592e1607ee8b986e1dedcedacf3d039459927c1c","e920278e37b120b29fe73f5347a143107ef28a92","298cdd10cde9a5485b43029c7e764b09e0eff56a","2026-12-02T19:04:47Z"],
            [5730103788,13,"8c4daa1d721b04fbb5680f4ed65e38d56025ab77","1d9d85b54e422b67e7a99eea796b662fa42cc244","591e08f668524250d8400e51616f17bfbba783d9","2026-12-09T12:48:30Z"],
        ]
        rows = [merged(*item) for item in inventory]
        prior_facts = previous['scopes'][DES]['pr']['facts']
        expected = {r['native']:r['proof'] for r in prior_facts}
        self.assertEqual({str(row['id']):proof(row) for row in rows},expected)
        frontier = {rid:scope['commit']['head'] for rid,scope in previous['scopes'].items()}
        bounds = {name:dict(proof=None,represented=[],covered=[]) for name in HISTORY}
        bounds['MERGES']['represented'] = [group(DES,'pr','5584480294')]
        bounds['COMMITS']['represented'] = ['e85804c3eeca8d8c9f926bec90cab6db37f8309fce8e3befae6c2a92789398d2']
        doc = dict(schema='DES-RECOVERY/1',seed=FC08_PIN,des_head=frontier[DES],
                   frontier=frontier,bounds=bounds,decisions=[],local=[])
        self.assertEqual(sha(encode(doc)),previous['authority'])
        boundary = dict(schema='des-merges-boundary/1',frontier=frontier[DES],
                        start=frontier[DES],historical=expected)
        doc['merge_boundary'] = boundary
        bounds['MERGES']['proof'] = sha(encode(boundary))
        raw = encode(doc)
        pin = sha(raw)
        a = authority(raw,pin)
        at = '2026-12-10T00:00:00Z'
        raw_grant = encode(dict(schema=RULES,migration=pin,owner=OWNER,
                               valid_from=at,expires=EXP,sources={DES:['merge']},keys={}))
        standing = grant(raw_grant,sha(raw_grant),pin,at),sha(raw_grant)
        peer = Sources()
        peer.des.head = frontier[DES]
        peer.des.prs = rows
        old_snapshot = json.loads(original[SNAPSHOT])
        catalog = (old_snapshot['projects'], ['isolated-activity-'+str(i) for i in range(8)])
        def scoped(adapter,kind,*args,**kwargs):
            if (adapter.repo,kind)==(DES,'pr'):
                return github_facts(adapter,kind,*args,**kwargs)
            prior = previous['scopes'][adapter.repo][kind]
            return prior['head'],prior['facts'],{}
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp)
            store = GitFiles(bare(local,'writer'),str(bare(local,'storage')),git,
                             'refs/heads/isolated',(STATE_PATH,SNAPSHOT))
            initial = store.save(None,original)
            fresh = GitFiles(bare(local,'fresh'),str(local/'storage'),git,
                             'refs/heads/isolated',(STATE_PATH,SNAPSHOT))
            self.assertEqual(fresh.current(),(initial,original))
            with patch('recovery_operational.github_facts',side_effect=scoped):
                after,snapshot,state = shadow_cycle(fresh,Path(os.environ['RECOVERY_SEED_FILE']).read_bytes(),
                    a,pin,peer.rest(),None,catalog,at,standing=standing,signatures=lambda *_:None,
                    workflow=GitHubProofs({},None,None,None))
            self.assertNotEqual(initial,after)
            self.assertEqual(state['scopes'][DES]['pr']['facts'],prior_facts)
            self.assertEqual(state['cutover'],previous['cutover'])
            self.assertEqual(state['public_head'],previous['public_head'])
            self.assertEqual(state['review']['MERGES'],11)
            self.assertEqual(state['credits'],previous['credits'])
            self.assertEqual(json.loads(snapshot)['metrics']['MERGES']['mode'],'BASELINE_DELTA')
            self.assertEqual(json.loads(snapshot)['metrics']['MERGES']['value'],119)
            for name in HISTORY:
                if name!='MERGES':
                    self.assertEqual(json.loads(snapshot)['metrics'][name],old_snapshot['metrics'][name])
            self.assertEqual(fresh.read(initial),original)
