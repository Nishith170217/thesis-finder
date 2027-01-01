"""Public employer feeds and explicitly configured job search pages."""
import os, re, json, time, logging
from urllib.parse import urljoin, urlsplit
from datetime import datetime
import requests
from bs4 import BeautifulSoup
from employer_sources import fetch_smartrecruiters
LOG=logging.getLogger(__name__)
STUDENT=re.compile(r'thesis|abschlussarbeit|masterarbeit|bachelorarbeit|werkstudent|working student|internship|praktik|student assistant|hilfskraft|masterand',re.I)

def jsonld(soup):
    def walk(x):
        if isinstance(x,list):
            for v in x: yield from walk(v)
        elif isinstance(x,dict):
            if 'JobPosting' in ([x.get('@type')] if isinstance(x.get('@type'),str) else x.get('@type') or []): yield x
            for k in ('@graph','itemListElement','item','mainEntity'):
                if k in x: yield from walk(x[k])
    for tag in soup.select('script[type="application/ld+json"]'):
        try: yield from walk(json.loads(tag.get_text()))
        except (ValueError,TypeError): continue

def normalize(d,url,company):
    title=d.get('title') or ''; desc=BeautifulSoup(d.get('description') or '', 'html.parser').get_text(' ',strip=True)
    if not STUDENT.search(title) or not desc: return None
    loc=d.get('jobLocation') or []; loc=loc if isinstance(loc,list) else [loc]
    cities=[]
    for item in loc:
        a=item.get('address') or {}; country=a.get('addressCountry',''); country=country.get('name','') if isinstance(country,dict) else country
        if str(country).lower() in ('de','deu','germany','deutschland'): cities.append(a.get('addressLocality') or '')
    if not cities: return None
    try: date=int(datetime.fromisoformat(d['datePosted'].replace('Z','+00:00')).timestamp())
    except (ValueError,KeyError,TypeError): date=None
    org=d.get('hiringOrganization') or {}
    return dict(title=title,description=desc,company_name=org.get('name') or company,location=', '.join([c for c in cities if c]+['Germany']),url=url,created_at=date,valid_through=d.get("validThrough"),tags=[],remote=d.get('jobLocationType')=='TELECOMMUTE')

def fetch_public_pages(company,search_url,link_pattern):
    """One public search page, bounded detail requests; no login or bypass."""
    host=urlsplit(search_url).netloc; jobs=[]; seen=set()
    with requests.Session() as s:
        r=s.get(search_url,timeout=30); r.raise_for_status(); soup=BeautifulSoup(r.text,'html.parser')
        for d in jsonld(soup):
            u=urljoin(r.url,d.get('url') or '')
            if urlsplit(u).netloc==host and u!=r.url:
                j=normalize(d,u,company)
                if j: jobs.append(j); seen.add(u)
        links=[]
        for a in soup.select('a[href]'):
            u=urljoin(r.url,a['href']).split('#')[0]
            if urlsplit(u).netloc==host and re.search(link_pattern,urlsplit(u).path,re.I) and u not in seen:
                seen.add(u); links.append(u)
        for u in links[:40]:
            time.sleep(2)
            try:
                r=s.get(u,timeout=30); r.raise_for_status()
                for d in jsonld(BeautifulSoup(r.text,'html.parser')):
                    j=normalize(d,r.url,company)
                    if j: jobs.append(j)
            except requests.RequestException: LOG.warning('%s detail unavailable',company)
    if not jobs: LOG.warning('%s: no matching structured postings; coverage unverified',company)
    return jobs

def sources():
    out=[]
    if os.getenv('ENABLE_BOSCH','1')=='1': out.append(('Bosch (experimental)',lambda:fetch_smartrecruiters('BoschGroup')))
    if os.getenv('ENABLE_AUDI','1')=='1' and not (os.getenv('AUDI_SEARCH_URL') and os.getenv('AUDI_LINK_PATTERN')):
        from audi import fetch_audi
        out.append(('Audi',fetch_audi))
    if os.getenv("ENABLE_SIEMENS","1")=="1" and not (os.getenv("SIEMENS_SEARCH_URL") and os.getenv("SIEMENS_LINK_PATTERN")):
        from siemens import fetch_siemens
        out.append(("Siemens",fetch_siemens))
    if os.getenv('ENABLE_BMW','1')=='1' and not (os.getenv('BMW_SEARCH_URL') and os.getenv('BMW_LINK_PATTERN')):
        from bmw import fetch_bmw
        out.append(('BMW',fetch_bmw))
    if os.getenv('ENABLE_DLR','1')=='1' and not (os.getenv('DLR_SEARCH_URL') and os.getenv('DLR_LINK_PATTERN')):
        from dlr import fetch_dlr
        out.append(('DLR',fetch_dlr))
    if os.getenv('ENABLE_INFINEON','1')=='1' and not (os.getenv('INFINEON_SEARCH_URL') and os.getenv('INFINEON_LINK_PATTERN')):
        from infineon import fetch_infineon
        out.append(('Infineon',fetch_infineon))
    if os.getenv("ENABLE_FAPS", "1") == "1":
        from faps import fetch_faps
        out.append(("FAPS", fetch_faps))
    if os.getenv("ENABLE_FORTISS", "1") == "1":
        from fortiss import fetch_fortiss
        out.append(("fortiss", fetch_fortiss))
    if os.getenv("ENABLE_FZI", "1") == "1":
        from fzi import fetch_fzi
        out.append(("FZI", fetch_fzi))
    if os.getenv("ENABLE_OFFIS", "1") == "1":
        from offis import fetch_offis
        out.append(("OFFIS", fetch_offis))
    from research_sources import fetch_cybervalley, fetch_mcml
    if os.getenv('ENABLE_CYBERVALLEY','1')=='1': out.append(('Cyber Valley',fetch_cybervalley))
    if os.getenv('ENABLE_MCML','1')=='1': out.append(('MCML',fetch_mcml))
    if os.getenv("ENABLE_HELMHOLTZ", "1") == "1":
        from helmholtz import fetch_helmholtz
        out.append(("Helmholtz Munich", fetch_helmholtz))
    # Explicit URLs allow adapting to changing career sites without guessing endpoints.
    for name in ('Audi','Siemens','BMW','DLR','Infineon'):
        if name in ('Audi','Siemens','BMW','DLR','Infineon') and os.getenv('ENABLE_'+name.upper(),'1')!='1': continue
        url=os.getenv(name.upper()+'_SEARCH_URL'); pattern=os.getenv(name.upper()+'_LINK_PATTERN')
        if url and pattern: out.append((name,lambda n=name,u=url,p=pattern:fetch_public_pages(n,u,p)))
    return out
