"""Production bridge; no external application URLs are fetched."""
import os, csv, logging, json
from pathlib import Path
import cybervalley, mcml
LOG=logging.getLogger(__name__)
_enquiries=None

def vacancy_ids(job):
    urls=[job.get('url','')]+list(job.get('external_application_urls') or [])
    return {i for u in urls if (i:=mcml.external_id(u))}

def reset_enquiries():
    global _enquiries
    _enquiries=None

def export_enquiries():
    if _enquiries is None:return
    fields=['title','url','vacancy_identity','employer','enquiry_kind','degree_status','topic_degree_evidence','enrollment_compatibility','group_enrollment_restrictions','project_reference_urls','matching_review','availability_status']
    p=Path('research_enquiries.csv'); tmp=p.with_suffix('.tmp')
    with tmp.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for r in _enquiries:
            w.writerow({k:json.dumps(r[k],ensure_ascii=False) if isinstance(r.get(k),(list,dict)) else r.get(k,'') for k in fields})
    tmp.replace(p)

def normalize(r):
    if not r.get('eligible') or r.get('category') not in ('direct_thesis','student_alternative') or r.get('degree_status')=='non_master' or r.get('availability_status')=='closed' or not r.get('description'):return None
    # Do not invent a location; known German city names are sufficient evidence.
    loc=r.get('location') or ''
    if loc.casefold() in ('tübingen','stuttgart','munich','münchen','garching','martinsried','freising'):loc+=', Germany'
    return dict(r,company_name=r.get('employer') or r['source'],location=loc,tags=[],remote=False,created_at=r.get('publication_date'),valid_through=r.get('application_deadline'))

def collect(report):
    if report['errors'] or report.get('unprocessed'):LOG.warning('Research source incomplete: %s errors, %s unprocessed',len(report['errors']),report.get('unprocessed'))
    return [j for r in report['samples'] if (j:=normalize(r)) is not None]

def fetch_cybervalley():
    if os.getenv('CYBERVALLEY_ACCESS_CONFIRMED')!='1':return []
    return collect(cybervalley.diagnostic(True,production=True))

def fetch_mcml():
    global _enquiries
    if os.getenv('MCML_ACCESS_CONFIRMED')!='1':return []
    groups=os.getenv('MCML_GROUPS_ACCESS_CONFIRMED')=='1'
    r=mcml.diagnostic(True,groups=groups,production=True)
    if groups and not r['errors'] and not any(p.get('structure',{}).get('truncated') for p in r['pages']):_enquiries=r['research_enquiries']
    return collect(r)
