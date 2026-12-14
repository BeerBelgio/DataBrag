"""A3 integration-only delta; no real token or remote storage in tests."""
import base64, hashlib, unittest, zlib, os, random
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from mc01_candidate import DES, pin, encode
from mc01_recovery import RecoveryCodec, STATE, SNAPSHOT
import mc01_prod_runtime as rt
from test_mc01_prod_runtime import Runtime, environment, event, run, WORKFLOW, control, env_control
from test_mc01_i3_prepare import AFTER

class LegacyRelay(Runtime):
    # Only this new test is selected, not inherited A2 suite by discovery.
    def test_notice_no_control(self):
        c=RecoveryCodec();old=rt.read_runtime(self.initial)[3][1]
        q=c.unseal(old[STATE]);q.update(public_head=self.o.head(),public_pin=c.sha(old[SNAPSHOT]));self.s.save(self.s.head(),{STATE:c.seal(q),SNAPSHOT:old[SNAPSHOT]})
        self.e.update(environment(self.f.x.f.a,self.f.x.f.rules[0],sender=367076888))
        # Actual legacy notice route, no independent control credential or pin.
        for k in list(self.e):
            if k.startswith('MC01_'):self.e.pop(k)
        self.f.x.add_first();self.svc.at=AFTER
        self.svc.cfg=None
        notice=event(367076888,dict(source=DES,kind='pr',native='92'))
        with patch.object(self.svc,'native',side_effect=AssertionError('unexpected COMMITS acquisition')):
            h,status=rt.intake(notice,self.e,self.svc)
            self.assertEqual(status,'LEGACY');self.assertEqual(self.val()['MERGES'],120);self.assertEqual(self.val()['COMMITS'],1370)
            self.assertIsNone(rt.read_runtime(self.s.current()[1])[2]);self.assertEqual(rt.intake(notice,self.e,self.svc),(h,'LEGACY'))
        print('A3 LEGACY RELAY WITHOUT CONTROL PASS')

class Segments(unittest.TestCase):
    def test_segments_and_control_rotation(self):
        # Deterministic incompressible synthetic input requiring multiple slots.
        material={'schema':'synthetic-only','data':base64.b64encode(random.Random(41).randbytes(100000)).decode()}
        raw=encode(material);b=base64.b64encode(zlib.compress(raw,9)).decode();self.assertGreater(len(b),48000)
        e={f'MC01_RUNTIME_MATERIAL_B64_{i+1}':b[i*48000:(i+1)*48000] for i in range(4)}
        self.assertEqual(rt.material_from_env(e,pin(material)),material)
        for changed in [dict(e,MC01_RUNTIME_MATERIAL_B64_2=''),dict(e,MC01_RUNTIME_MATERIAL_B64_1='A'*49153),dict(e,MC01_RUNTIME_MATERIAL_B64_4='AAAA')]:
            with self.assertRaises((ValueError,TypeError,zlib.error)):rt.material_from_env(changed,pin(material))
        with self.assertRaises(ValueError):rt.material_from_env(e,'f'*64)
        # Reject trailing compressed data and over-bound expansion.
        for z in [zlib.compress(raw)+b'x',zlib.compress(b'A'*(256*1024+1))]:
            q=base64.b64encode(z).decode();e2={f'MC01_RUNTIME_MATERIAL_B64_{i+1}':q[i*48000:(i+1)*48000] for i in range(4)}
            with self.assertRaises(ValueError):rt.material_from_env(e2,pin(material))
        print('A3 SEGMENTED MATERIAL POSITIVE AND NEGATIVE PASS')

class Wiring(unittest.TestCase):
    def test_exact_workflow_and_production_guard(self):
        raw=Path(rt.WF).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),'85672b42cf020eb4f7a3906f005ee4dfb9fbb127ed6a03b6295ff7da8fa6d92f')
        self.assertIn(b'group: databrag-recovery-storage\n  queue: max\n  cancel-in-progress: false',raw)
        self.assertIn(b'github.ref == \'refs/heads/main\'',raw)
        self.assertIn(b'python3 -B mc01_prod_runtime.py',raw)
        self.assertIn(b'environment: recovery-databrag',raw)
        self.assertIn(b'contents: write\n      actions: read',raw)
        # Actual production validator must reject branch/push even if other fields look right.
        from test_mc01_prod_runtime import environment,run,event
        e={'RECOVERY_MODE':'live','RECOVERY_ALLOW_LIVE':'yes','GITHUB_REPOSITORY_ID':rt.PROVIDER_ID,'GITHUB_REPOSITORY':rt.REPO,'GITHUB_REF':'refs/heads/echo/mc01-prod-a3','GITHUB_WORKFLOW_REF':rt.REPO+'/'+rt.WF+'@refs/heads/echo/mc01-prod-a3','GITHUB_EVENT_NAME':'push','GITHUB_RUN_ATTEMPT':'1'}
        with self.assertRaises(ValueError):rt.authenticated_context(event(),e,{},raw)
        print('A3 PRODUCTION ENTRYPOINT DENIES QUALIFICATION BRANCH')
