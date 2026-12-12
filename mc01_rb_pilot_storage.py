"""Dedicated pilot GitFiles guard. No use of production storage refs.
No caller-supplied branch selector. Credentials/config must be separately
authorized and installed before any actual workflow execution.
"""
import os
from mc01_candidate import checked,require,oid,digest
from recovery_git import GitFiles
REF='refs/heads/mc01-rb-pilot-storage'
URL='https://github.com/BeerBelgio/DataBrag.git'
class PilotStorage(GitFiles):
    def __init__(self,work,address,run,ref,paths,*,gate,gate_pin):
        super().__init__(work,address,run,ref,paths)
        self.gate=checked(gate,gate_pin);self.gate_pin=gate_pin;self.check()
    def check(self):
        g=self.gate
        require(self.ref==REF and self.address==URL and self.paths=={'checkpoint.json','snapshots/current.json'} and
                g['scope']=='AUTHENTIC_PILOT_ONLY' and g['storage_ref']==REF and oid(g['workflow_sha']) and
                digest(g['config_pin']) and os.environ.get('MC01_RB_PILOT_GATE_PIN')==self.gate_pin and
                os.environ.get('GITHUB_REPOSITORY_ID')=='1471968926' and os.environ.get('GITHUB_EVENT_NAME')=='workflow_dispatch' and
                os.environ.get('GITHUB_REF')=='refs/heads/main' and os.environ.get('GITHUB_SHA')==g['workflow_sha'] and
                os.environ.get('GITHUB_RUN_ATTEMPT')=='1' and os.environ.get('GITHUB_ACTOR_ID')=='310602177','authentic pilot gate')
        return True
    def save(self,expected,files):
        self.check();return super().save(expected,files)
