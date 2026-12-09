"""Revocable prospective rules for the BeerBelgio recovery deployment.

This is separate from the migration inventory. Qualification uses the GitHub
signature service plus the independently approved signing keys and Git lineage.
"""
from datetime import datetime, timezone
import http.client
import json
import re

from memory import instant, require
from operational_snapshot import DES_REGISTRY_CANDIDATE, parse
from snapshot_provider import encode, fields, sha


RULES = 'DES-STANDING/1'
OWNER = 310602177
MAX_SIGNATURE_LOOKUPS = 32
COMMIT_QUERY = '''query RecoverySignature($name: String!, $oid: GitObjectID!) {
  repository(owner: "BeerBelgio", name: $name) {
    databaseId
    object(oid: $oid) {
      ... on Commit {
        oid
        signature {
          __typename isValid state wasSignedByGitHub signer { databaseId }
          ... on SshSignature { keyFingerprint }
          ... on GpgSignature { keyId }
        }
      }
    }
  }
  rateLimit { remaining }
}'''


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def grant(raw, pin, migration_pin, at):
    doc = parse(raw, pin, limit=16 * 1024)
    fields(doc, 'schema migration owner valid_from expires sources keys')
    require(doc['schema'] == RULES and doc['migration'] == migration_pin and doc['owner'] == OWNER,
            'standing authority binding')
    require(instant(doc['valid_from']) <= instant(at) < instant(doc['expires']), 'standing authority inactive')
    require(type(doc['sources']) is dict and doc['sources'] and
            set(doc['sources']) <= set(DES_REGISTRY_CANDIDATE), 'standing source scope')
    for rid, kinds in doc['sources'].items():
        require(type(kinds) is list and kinds and kinds == sorted(set(kinds)) and
                set(kinds) <= {'commit', 'pages', 'release', 'merge', 'collaboration'} and
                ('merge' not in kinds or rid == '1478953693') and
                ('pages' not in kinds or rid != '1478953693'),
                'standing rule scope')
    require(type(doc['keys']) is dict and set(doc['keys']) <= {'GpgSignature', 'SshSignature'},
            'standing signer types')
    # Only independently evidenced release and DES merge routes can operate
    # without personal signing keys. Every signature-dependent route keeps
    # the previous non-empty requirement, including mixed grants.
    routes = {kind for kinds in doc['sources'].values() for kind in kinds}
    require(doc['keys'] or routes <= {'merge', 'release'}, 'standing signing keys required')
    for values in doc['keys'].values():
        require(type(values) is list and values == sorted(set(values)) and values and
                all(re.fullmatch(r'[A-Za-z0-9_:+/=.\-]{8,128}', k) for k in values), 'standing signing keys')
    return doc


def configured(env, migration_pin, at):
    """Workflow variables are independent of notices and collected payloads."""
    import base64

    status = env.get('RECOVERY_STANDING_ENABLED', '')
    require(status in ('', 'no', 'yes'), 'standing switch')
    if status != 'yes':
        require(env.get('RECOVERY_MODE') != 'live', 'live requires prospective authority')
        return None
    pin = env.get('RECOVERY_STANDING_SHA256')
    raw = base64.b64decode(env['RECOVERY_STANDING_B64'], validate=True)
    return grant(raw, pin, migration_pin, at), pin


class GitHubSignatures:
    def __init__(self, token, *, budget=MAX_SIGNATURE_LOOKUPS):
        require(type(token) is str and re.fullmatch(r'[!-~]+', token), 'signature credential')
        require(type(budget) is int and 0 < budget <= MAX_SIGNATURE_LOOKUPS, 'signature quota')
        self.token, self.budget, self.requests = token, budget, 0

    def __call__(self, rid, oid):
        require(rid in DES_REGISTRY_CANDIDATE and re.fullmatch('[a-f0-9]{40}', oid), 'signature locator')
        require(self.requests < self.budget, 'signature lookup cap')
        self.requests += 1
        name = DES_REGISTRY_CANDIDATE[rid][0].split('/')[1]
        body = encode(dict(query=COMMIT_QUERY, variables=dict(name=name, oid=oid)))
        c = http.client.HTTPSConnection('api.github.com', timeout=20)
        headers = {'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json',
                   'Accept': 'application/json', 'User-Agent': 'beerbelgio-standing'}
        try:
            # A fixed GraphQL query, without mutations or arbitrary caller text.
            c.request('POST', '/graphql', body=body, headers=headers)
            response = c.getresponse()
            require(response.status == 200 and not response.getheader('Retry-After'), 'signature API unavailable')
            raw = response.read(64 * 1024 + 1)
            require(len(raw) <= 64 * 1024, 'signature response bound')
            outcome = json.loads(raw)
            require(not outcome.get('errors'), 'signature query incomplete')
            data = outcome['data']
            require(type(data['rateLimit']['remaining']) is int and
                    data['rateLimit']['remaining'] >= 50, 'signature API quota floor')
            obj = data['repository']
            require(obj['databaseId'] == int(rid) and obj['object']['oid'] == oid, 'signature object mismatch')
            return obj['object']['signature']
        finally:
            c.close()


def classify_commit(row, *, source, on_first_parent, doc, lookup):
    accounts = (row.get('author'), row.get('committer'))
    if any(a and a.get('type') == 'Bot' for a in accounts):
        return 'EXCLUDED', 'bot'
    # Account associations are only a prefilter. The signature service must
    # independently bind an approved key and owner to this exact object.
    if not on_first_parent or len(row['parents']) != 1 or any(
        not a or a.get('type') != 'User' or a.get('id') != OWNER for a in accounts
    ):
        return 'REVIEW', 'lineage-or-account'
    message = row['commit'].get('message')
    if not isinstance(message, str) or re.search(r'co[ -]authored[ -]by', message, re.I):
        return 'REVIEW', 'mixed-or-unknown'
    s = lookup(source, row['sha'])
    if not isinstance(s, dict):
        return 'REVIEW', 'no-signature'
    kind = s.get('__typename')
    key = s.get('keyFingerprint' if kind == 'SshSignature' else 'keyId')
    proof = dict(kind=kind, valid=s.get('isValid'), state=s.get('state'),
                 github_key=s.get('wasSignedByGitHub'), signer=(s.get('signer') or {}).get('databaseId'),
                 key=key)
    if (proof['valid'] is not True or proof['state'] != 'VALID' or proof['github_key'] is not False or
            proof['signer'] != OWNER or key not in doc['keys'].get(kind, ())):
        return 'REVIEW', 'signature-not-authorized'
    return 'ELIGIBLE', sha(encode([source, row['sha'], row['parents'][0]['sha'], proof]))
