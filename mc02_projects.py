"""Catalogue identity, not GitHub enrollment. Explicit pinned candidate registry."""
from mc01_candidate import checked,digest,oid,require,pin,SOURCES
from mc02_receipts import ident,KINDS,validate,identity
CATALOG_PIN='51ad223f2deb75cbf04a8c9748689980a380d621'
PROJECTS=('b4-m4l','benchmark-performance-tools','bridge','consequence-of-time','databrag','digest','email-signatures','hub-sonodgtl','index-html','window-recorder')
REPOS={'1366402920':'hub-sonodgtl','1383674086':'index-html','1427040556':'b4-m4l'}
DES='1478953693'
def candidate():
    return dict(schema='mc02-project-registry/1',scope='ISOLATED_ONLY',catalog_head=CATALOG_PIN,projects=list(PROJECTS),pages=dict(REPOS))
def registry(doc,dp,catalog):
    d=checked(doc,dp)
    require(set(d)=={'schema','scope','catalog_head','projects','pages'} and d['schema']=='mc02-project-registry/1' and d['scope']=='ISOLATED_ONLY' and oid(d['catalog_head']),'project registry')
    require(d['projects']==sorted(set(d['projects'])) and all(ident(x) and not x.isdecimal() for x in d['projects']),'canonical IDs')
    require(d['pages']==REPOS and set(REPOS.values())<=set(d['projects']),'native Pages catalogue binding')
    require(sorted(x['id'] for x in catalog)==d['projects'],'catalog drift')
    return d
def receipt_project(r,doc,dp,catalog):
    d=registry(doc,dp,catalog);r=validate(r)
    require(r['project'] in d['projects'],'unknown project')
    if r['source'] is not None:
        require(d['pages'].get(r['source']['repository'])==r['project'],'source/project alias')
    return r
def journal_anchor(doc,dp,catalog):
    d=registry(doc,dp,catalog)
    # Custody locator, not attribution to the DES repository.
    return dict(repository=DES,head=d['catalog_head'])
