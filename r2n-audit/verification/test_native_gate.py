import unittest
from copy import deepcopy
from pathlib import Path
from native_gate import *
from attestation_preview import verify_preview

class NewSeams(unittest.TestCase):
    def setUp(self):
        self.role={'push':True,'admin':False};self.rows=[{'id':'1','draft':True}]
    def assess(self,**kw):
        a=dict(owner_id=OWNER,reader_id=OWNER,owner_rows=self.rows,reader_rows=self.rows,owner_stable=True,reader_stable=True,reader_role=self.role,witnesses=['1']);a.update(kw);return assess(**a)
    def test_empty_is_not_visibility(self):self.assertEqual(self.assess(owner_rows=[],reader_rows=[],witnesses=[]),'BLOCKED_NO_NATURAL_DRAFT_WITNESS')
    def test_role_not_scope(self):self.assertEqual(self.assess(),'OBSERVED_DRAFT_VISIBILITY_SCOPE_REVIEW_REQUIRED')
    def test_missing_role(self):self.assertEqual(self.assess(reader_role={}),'BLOCKED_CURRENT_RUNTIME_ROLE_GATE')
    def test_owner_identity(self):self.assertEqual(self.assess(reader_id=1),'BLOCKED_OWNER_IDENTITY')
    def test_missing_witness(self):self.assertEqual(self.assess(witnesses=[]),'BLOCKED_DIRECT_DRAFT_READBACK')
    def test_hidden_draft(self):self.assertEqual(self.assess(reader_rows=[]),'BLOCKED_VISIBILITY_MISMATCH')
    def test_drift(self):self.assertEqual(self.assess(reader_stable=False),'BLOCKED_DRIFT')
    def test_eight_templates(self):
        root=Path(__file__).resolve().parents[1]/'producer-kit'
        for r,repo in REGISTRY.items():
            src=(root/(repo.split('/')[1]+'.receipt.yml.in')).read_text();out=caller(src,'a'*40,repo);self.assertNotIn('<REVIEWED',out);self.assertIn('@'+'a'*40,out)
            with self.assertRaises(ValueError):caller(src,'main',repo)
            with self.assertRaises(ValueError):caller(src,'a'*40,'BeerBelgio/mc01-rb-pilot-custody')
    def test_attestation_fail_closed(self):
        e=dict(control_pin='a'*64,boundary_pin='b'*64,storage='c'*40,output='d'*40,checkpoint='e'*64,snapshot='f'*64)
        a=dict(schema='mc01-r2n-owner-readback-proposal/1',scope='PROPOSAL_ONLY_NO_CREDIT',owner=OWNER,kind='ZERO',candidate=HEAD,workflow=INTAKE,publisher=PUBLISHER,issued_at='2026-12-14T12:00:00Z',expires='2026-12-14T12:05:00Z',sources=sorted(REGISTRY),readback_1='1'*64,readback_2='1'*64,draft_pin=None,draft_count=0,armed=[],operation='SEAL',metadata_disclosure=False,**e)
        def check(doc=a,p=None,verify=lambda raw:True,expected=e,at='2026-12-14T12:01:00Z',pub='1'*64):return verify_preview(doc,p or pin(doc),verify,expected,at,pub)
        self.assertEqual(check(),'PREVIEW_ONLY_NO_CREDIT')
        for kw in [dict(p='0'*64),dict(verify=None),dict(verify=lambda raw:False),dict(at='2026-12-14T12:05:00Z'),dict(pub='2'*64),dict(expected=dict(e,storage='0'*40))]:
            with self.assertRaises(ValueError):check(**kw)
        for key,value in [('draft_count',1),('armed',['1383674086']),('candidate','0'*40),('readback_2','0'*64),('sources',['1383674086']),('expires','2026-12-14T13:00:00Z')]:
            d=deepcopy(a);d[key]=value
            with self.assertRaises(ValueError):check(d)
        d=deepcopy(a);d.update(kind='DRAFT',sources=['1383674086'],armed=['1383674086'],draft_count=1,draft_pin='9'*64,operation='PUBLISH',metadata_disclosure=True)
        self.assertEqual(check(d,expected=dict(e,draft_pin='9'*64)),'PREVIEW_ONLY_NO_CREDIT')
        with self.assertRaises(ValueError):check(d,expected=dict(e,draft_pin='8'*64))
        d['metadata_disclosure']=False
        with self.assertRaises(ValueError):check(d,expected=dict(e,draft_pin='9'*64))

if __name__=='__main__':unittest.main()
