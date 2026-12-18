"""Public R2 input and synthetic controls. Do not query owner variables in Actions."""
from copy import deepcopy
from pathlib import Path
import os
import unittest
from unittest.mock import patch

from patrimony import rebind as p
from test_mc01_prod_a import ctl
from test_mc01_prod_runtime import control


class Rebind(unittest.TestCase):
    def setUp(self):
        self.files = {p.STATE: Path(os.environ['PATRIMONY_CHECKPOINT']).read_bytes(),
                      p.SNAPSHOT: Path(os.environ['PATRIMONY_LEGACY']).read_bytes()}
        core, _, state, lane = p.baseline(self.files)
        self.at = '2026-12-18T13:54:00Z'
        self.heads = {repo: z['head'] for repo, z in p.REV.items()}
        self.previous = ctl(core,'COMMITS',p.rt.BOUNDARY,p.rt.x2_trust(),
                            generation=9, previous='1'*64)
        self.previous.update(candidate=p.REV[p.DB]['base'], workflow=p.OLD_WF)
        self.lane = dict(lane, config=p.pin(self.previous))
        self.runtime = control(dict(RECOVERY_DB_HEAD=self.previous['candidate'],
                                    RECOVERY_RUNTIME_WORKFLOW_SHA256=p.OLD_WF),
                               dict(custody={}), self.previous)
        self.old = {p.RUNTIME:self.runtime, p.MILE:state['history'][-1]}
        self.owner = state['owner_publications']['history'][-1]
        self.core = core

    def test_exact_write_set_without_authority_changes(self):
        db = self.heads[p.DB]
        prior = deepcopy(self.old)
        m = p.milestone(self.files, db, self.at)
        result = p.runtime_control(self.runtime, self.lane, db)
        nxt = result['enrollment']
        self.assertEqual(nxt['generation'],10)
        self.assertEqual(result['technical_rebind'],self.previous)
        self.assertEqual(nxt['sources'],self.previous['sources'])
        p.rt.enrollment(nxt,p.pin(nxt),self.core,'COMMITS',self.at,self.lane,
                        candidate_head=db,workflow_pin=p.WF,
                        trust_pin=p.pin(p.rt.x2_trust()),isolated_root=p.rt.ISO_ROOT)
        plan = p.rows(self.old,{p.RUNTIME:result,p.MILE:m},db,self.heads[p.DG])
        self.assertEqual(self.old,prior)
        self.assertEqual(len(plan),16)
        self.assertEqual((plan[-1]['repo'],plan[-1]['name']),(p.DB,'RECOVERY_DB_HEAD'))
        self.assertFalse(any('OWNER' in r['name'] or 'PATRIMONY' in r['name'] for r in plan))
        self.assertEqual({r['repo'] for r in plan if r['name']=='MC01_MILESTONE_PROVIDER_HEAD'},
                         set(p.SOURCES.values()))
        self.assertEqual(m['armed'],prior[p.MILE]['armed'])

    def test_drift_fails_closed(self):
        head = self.heads[p.DB]
        with self.assertRaises(ValueError):
            p.runtime_control(self.runtime,dict(self.lane, config='a'*64),head)
        with self.assertRaises(ValueError):
            p.milestone(self.files,head,'2027-01-09T16:47:24Z')
        with self.assertRaises(ValueError):
            p.rt.check_rebind(self.previous,dict(self.previous,candidate=head,workflow=p.WF,
                previous=p.pin(self.previous),generation=10,authority_root='9'*64),self.lane)
        with patch.dict(os.environ, GITHUB_ACTIONS='true'), patch.object(p,'get') as api:
            with self.assertRaises(ValueError):
                p.owner_plan(self.files,self.heads,None,self.at)
            api.assert_not_called()
