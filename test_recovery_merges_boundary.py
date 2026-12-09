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

