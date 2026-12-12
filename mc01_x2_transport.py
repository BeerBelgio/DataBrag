"""X2 four-source GET-only candidate. Explicit trusted binding input; no writer."""
import base64
import hashlib
import re
from transport import Rest
from mc01_candidate import DES, oid, require
from mc01_adapters import LOCATORS
from mc01_crossrepo import PROBE, POLICY, REUSABLE
from mc01_probe import CALLER
import recovery_workflow as legacy

REGISTRY = 'SYSTEM/RECOVERY-SOURCES.json'

class X2Rest(Rest):
    def __init__(self, bindings, central, **kwargs):
        require(set(bindings) == set(LOCATORS) and oid(central), 'X2 source inventory')
        self.contents = {}
        self.workflows = {}
        self.cross = set()
        def permit(base, path, refs):
            require(all(oid(x) for x in refs), 'X2 content refs')
            self.contents[base + '/contents/' + path] = set(refs)
        for rid, s in bindings.items():
            require(s['name'] == LOCATORS[rid] and type(s['pr']) is int and s['pr'] > 0
                    and type(s['workflow']) is int and s['workflow'] > 0
                    and all(oid(s[k]) for k in ('base','head','merge')), 'X2 binding')
            b = '/repos/' + s['name']
            self.workflows[b + '/actions/workflows/' + str(s['workflow']) + '/runs'] = rid
            if rid == DES:
                for p in (legacy.POLICY, legacy.PROBE, legacy.PROBE_SCRIPT, legacy.VERIFIER, legacy.DOCUMENT_CI):
                    permit(b, p, (s['base'], s['head'], central))
                permit(b, 'SYSTEM/ATTRIBUTION/mandates/pr-' + str(s['pr']) + '.json', (s['head'],))
                for p in (PROBE, POLICY, REUSABLE, REGISTRY):
                    permit(b, p, (central,))
            else:
                self.cross.add(b)
                permit(b, CALLER, (s['base'], s['head']))
                permit(b, '.des/attribution/mandates/pr-' + str(s['pr']) + '.json', (s['head'],))
        super().__init__(list(LOCATORS.values()), **kwargs)

    def _allowed(self, path, q):
        require(isinstance(path, str) and isinstance(q, dict)
                and not any(c in path for c in ('?', '#', '\\', '%', '\r', '\n'))
                and all(x not in ('.','..') for x in path.split('/'))
                and any(path == b or path.startswith(b + '/') for b in self.bases), 'X2 path guard')
        if '/contents/' in path:
            require(path in self.contents and set(q) == {'ref'} and isinstance(q['ref'],str)
                    and q['ref'] in self.contents[path], 'X2 pinned bytes only')
            return
        if any(re.fullmatch(re.escape(b) + r'/git/(commits|trees)/[a-f0-9]{40}',path) for b in self.cross):
            require(not q, 'X2 immutable object query')
            return
        if q.get('event') == 'pull_request_target':
            require(path in self.workflows and self.workflows[path] != DES, 'X2 source workflow scope')
            rest = dict(q)
            del rest['event']
            return super()._allowed(path,rest)
        return super()._allowed(path,q)

    def bytes_at(self, name, ref, path):
        b = self.get('/repos/' + name + '/contents/' + path, {'ref':ref}).body
        require(b['type']=='file' and b['path']==path and b['encoding']=='base64', 'X2 blob shape')
        raw = base64.b64decode(''.join(b['content'].split()), validate=True)
        require(0 < len(raw) <= 1024*1024 and len(raw)==b['size'] and
                hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()==b['sha'], 'X2 blob identity')
        return raw
