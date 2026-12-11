import json,unittest
from mc01_probe import *
R=1383674086;A='a'*40;B='b'*40

def declaration(**changes):
    return encode(dict(dict(schema='MC01_ATTRIBUTION_V1',repository_id=R,pull_request=7,mandate_ref='DES-TEST',executor_role='OWNER_DELEGATED',executors=['Echo'],collaboration='NONE_DECLARED',acceptance='OWNER_AUTHENTICATED_MERGE',scope='EXACT_PR_HEAD'),**changes))

def obj(**changes):
    base=dict(sha=B,parents=[{'sha':A}],author={'id':OWNER,'type':'User'},committer={'id':OWNER,'type':'User'},commit={'message':'fixture','author':{'name':'owner'},'verification':{'verified':False,'reason':'unsigned','signature':None}})
    base.update(changes);return base
class Fake:
    rid=R;base='/repos/'+SOURCES[R]
    def __init__(self):self.truncated=False;self.drift=False;self.mixed=False;self.draft=False;self.rewrite=False;self.mode="100644"
    def get(self,path):
        if path==self.base:return dict(id=R,full_name=SOURCES[R],private=False,archived=False,default_branch='main'),''
        if path.endswith('/pulls/7'):return dict(id=100,number=7,state='open',draft=self.draft,user={'id':OWNER},base={'ref':'main','repo':{'id':R},'sha':A},head={'repo':{'id':R},'sha':B},commits=1),''
        if path.endswith('/git/ref/heads/main'):return {'object':{'sha':A}},''
        if path.endswith('/commits/'+B):return obj(parents=[{'sha':'c'*40}]) if self.drift else obj(),''
        raise AssertionError(path)
    def tree_entries(self,ref,path):
        previous={'pr-1.json':dict(type='blob',mode='100644',sha='1'*40)}
        if ref==A:return previous
        if self.rewrite:previous['pr-1.json']['sha']='2'*40
        return dict(previous,**{'pr-7.json':dict(type='blob',mode=self.mode,sha='3'*40)})
    def blob(self,ref,path):return declaration()
    def pages(self,path,envelope=None,key='sha'):
        row=obj()
        if self.mixed:row['commit']['message']='Co-authored-by: external'
        if envelope:return [row],dict(base_commit={'sha':A},merge_base_commit={'sha':A},status='ahead',behind_by=0,ahead_by=1,total_commits=1)
        return ([] if self.truncated else [row]),None
class Probe(unittest.TestCase):
    def test_exact_inventory(self):
        p=premerge(Fake(),7,A,B);self.assertEqual(p['commit_count'],1);self.assertEqual(p['inventory_sha256'],pin([B]));self.assertEqual(p['manifest_sha256'],sha(declaration()))
    def test_reject_other_repo(self):
        with self.assertRaises(Blocked):manifest(declaration(repository_id=1366402920),R,7)
    def test_reject_mixed(self):
        with self.assertRaises(Blocked):manifest(declaration(collaboration='MIXED'),R,7)
    def test_reject_missing_page(self):
        f=Fake();f.truncated=True
        with self.assertRaises(Blocked):premerge(f,7,A,B)
    def test_reject_drift(self):
        f=Fake();f.drift=True
        with self.assertRaises(Blocked):premerge(f,7,A,B)
    def test_reject_coauthor(self):
        f=Fake();f.mixed=True
        with self.assertRaises(Blocked):premerge(f,7,A,B)
    def test_duplicate_manifest_field(self):
        raw=declaration().replace(b'{',b'{"schema":"fake",',1)
        with self.assertRaises(Blocked):manifest(raw,R,7)
    def test_draft(self):
        f=Fake();f.draft=True
        with self.assertRaises(Blocked):premerge(f,7,A,B)
    def test_previous_immutable(self):
        f=Fake();f.rewrite=True
        with self.assertRaises(Blocked):premerge(f,7,A,B)
    def test_git_mode(self):
        for mode in ('120000','100755','160000'):
            f=Fake();f.mode=mode
            with self.assertRaises(Blocked):premerge(f,7,A,B)
if __name__=='__main__':unittest.main()
