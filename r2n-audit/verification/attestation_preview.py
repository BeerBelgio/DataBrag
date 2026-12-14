"""Conditional design harness, NOT a provider patch or authority issuer.
The verifier is deliberately injected: until independently trusted owner signature
provenance and native quiescence are reviewed, no production caller exists.
"""
from native_gate import *
from datetime import timedelta

FIELDS={'schema','scope','owner','kind','candidate','workflow','publisher','control_pin','boundary_pin','storage','output','checkpoint','snapshot','issued_at','expires','sources','readback_1','readback_2','draft_pin','draft_count','armed','operation','metadata_disclosure'}

def verify_preview(doc,independent_pin,signature_verifier,expected,clock,current_public_pin):
    require(set(doc)==FIELDS and doc['schema']=='mc01-r2n-owner-readback-proposal/1' and doc['scope']=='PROPOSAL_ONLY_NO_CREDIT' and doc['owner']==OWNER,'proposal schema')
    require(digest(independent_pin) and pin(doc)==independent_pin,'independent approval pin')
    require(callable(signature_verifier) and signature_verifier(canonical(doc)) is True,'independent owner provenance unavailable')
    require(doc['candidate']==HEAD and doc['workflow']==INTAKE and doc['publisher']==PUBLISHER,'provider binding')
    for k in ('control_pin','boundary_pin','storage','output','checkpoint','snapshot'):
        require(doc[k]==expected[k] and (oid(doc[k]) if k in ('storage','output') else digest(doc[k])),'exact current binding')
    start,end,at=map(utc,(doc['issued_at'],doc['expires'],clock));require(start<=at<end and timedelta(0)<end-start<=timedelta(minutes=5),'short readback window')
    require(doc['readback_1']==doc['readback_2']==current_public_pin and digest(current_public_pin),'double readback/public drift')
    if doc['kind']=='ZERO':
        require(doc['sources']==sorted(REGISTRY) and doc['draft_count']==0 and doc['draft_pin'] is None and doc['armed']==[] and doc['operation']=='SEAL' and doc['metadata_disclosure'] is False,'zero privacy and scope')
    elif doc['kind']=='DRAFT':
        require(len(doc['sources'])==1 and doc['sources']==doc['armed'] and doc['armed'][0] in REGISTRY and doc['draft_count']==1 and digest(doc['draft_pin']) and doc['operation'] in ('PUBLISH','CANCEL') and doc['metadata_disclosure'] is True,'single authorized draft/disclosure')
        require(doc['draft_pin']==expected['draft_pin'],'draft binding drift')
    else:raise ValueError('unsupported attestation kind')
    return 'PREVIEW_ONLY_NO_CREDIT'
