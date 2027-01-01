"""fortiss V13.3 standalone diagnostic. Public pages only; fail closed on access restrictions."""
import argparse, json, re, time
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup

BASE='https://www.fortiss.org'
LIST=BASE+'/en/career/job-openings'
AGENT='ThesisAssistant/13.3 (personal thesis search)'
ID=re.compile(r'Job\s*[-–]?\s*ID\s*:\s*([\w-]+)',re.I)

def discover(html):
    soup=BeautifulSoup(html,'html.parser'); found={}
    for a in soup.select('a[href]'):
        u=urljoin(LIST,a['href']); p=urlsplit(u)
        if p.scheme=='https' and p.netloc=='www.fortiss.org' and re.match(r'^/en/career/(?:masters-thesis|bachelors-thesis|working-student|internship)[-/]',p.path):
            hint=a.get_text(' ',strip=True)
            if BASE+p.path not in found or len(hint)>len(found[BASE+p.path]): found[BASE+p.path]=hint
    return found

def resolve_title(heading,hint):
    # Prefer a substantive listing title when the detail heading conflicts.
    hint=re.sub(r'\s+',' ',hint or '').strip()
    valid=30 <= len(hint) <= 300 and len(hint.split()) >= 5 and not re.search(r'^(read more|apply|learn more)\b',hint,re.I)
    def norm(x):
        x=re.sub(r"^master[’'s ]* thesis\b",'',x,flags=re.I)
        return re.sub(r'[^a-z0-9]','',x.lower())
    conflict=valid and norm(hint)!=norm(heading)
    return ('Master’s thesis '+re.sub(r"^master[’'s ]* thesis\s*",'',hint,flags=re.I) if conflict else heading), bool(conflict)

UNPAID=re.compile(r'\bunpaid\b|\bnot\s+(?:be\s+)?(?:remunerated|paid|compensated)\b|\bno\s+(?:remuneration|salary|compensation|payment)\b|\b(?:unbezahlt|unvergütet|keine vergütung|nicht bezahlt|nicht vergütet)\b',re.I)
PAID=re.compile(r'\b(?:paid thesis|paid master.?s? thesis|will be remunerated|is remunerated|monthly salary|monthly stipend|competitive salary|vergütung wird gezahlt)\b',re.I)

def payment_status(lines):
    negative=any(UNPAID.search(x) for x in lines)
    positive=any(PAID.search(x) and not UNPAID.search(x) for x in lines)
    return 'conflicting' if negative and positive else 'unpaid' if negative else 'paid' if positive else 'unknown'

def workplace(lines):
    for line in lines:
        m=re.search(r'^(?:work(?:place| location)|job location|location|arbeitsort|einsatzort|standort)\s*:\s*(Munich|München|Garching)(?:\s*,\s*(?:Germany|Deutschland|Bavaria|Bayern))?\s*$',line,re.I)
        if m: return m.group(1)+', Germany',line
    return 'Germany',None

def parse(html,url,hint,production=False):
    soup=BeautifulSoup(html,'html.parser')
    h=next((x for x in soup.find_all('h1') if re.search(r'thesis|student|internship',x.get_text(' ',strip=True),re.I)),None)
    if not h: raise ValueError('vacancy heading missing')
    lines=[]
    for node in h.find_all_next(['p','li','h2','h3','h4']):
        s=node.get_text(' ',strip=True)
        if re.search(r'have we piqued|follow us|human resources',s,re.I): break
        if s and not re.search(r'@|phone:|contact:',s,re.I): lines.append(s)
    text='\n'.join(lines); ids=set(ID.findall(soup.get_text(' ',strip=True)))
    if len(ids)!=1 or len(text)<150: raise ValueError('detail identity or description missing')
    def evidence(pattern): return [s[:350] for s in lines if re.search(pattern,s,re.I)][:8]
    heading=h.get_text(' ',strip=True)
    title,conflict=resolve_title(heading,hint)
    location,location_evidence=workplace(lines)
    payment=payment_status(lines)
    job=dict(title=title,description=text,company_name='fortiss',location=location,url=url,source='fortiss',tags=[],remote=False,created_at=None)
    result=dict(job_id=ids.pop(),title=title,url=url,description_length=len(text),location=location,location_note='Explicit workplace label' if location_evidence else 'Institute country; exact workplace unverified',location_evidence=location_evidence,listing_title=hint,detail_title=heading,title_conflict=conflict,payment_status=payment,publication_date=None,availability_status='unconfirmed',industry_evidence=evidence(r'industri(?:al|e) partner|industry partner|collaboration with industr'),payment_evidence=[x[:350] for x in lines if UNPAID.search(x) or PAID.search(x)][:8],eligibility_evidence=evidence(r'master student|m\.sc\.|master.?s student|enrolled'),master_thesis=bool(re.search(r'master.?s? thesis',title,re.I)))
    job.update(payment_status=payment, job_id=result["job_id"], title_conflict=conflict, listing_title=hint, detail_title=heading, industry_evidence=result["industry_evidence"], payment_evidence=result["payment_evidence"])
    if production: return job
    try:
        from main import evaluate_opportunity
        review=evaluate_opportunity(job)
        if isinstance(review,dict):
            # Keep global weights unchanged; suppress false positive payment bonus locally.
            if payment in ('unpaid','conflicting'):
                review['score']=review.get('score',0)-review.get('financial_bonus',0)
                review['financial_bonus']=0
                review['financial_support']=[]
            result['matching_review']={k:review[k] for k in ('relevant','score','category','matching_interests','location_priority','freshness_status','financial_bonus','financial_support') if k in review}
    except Exception as e: result['matching_error']=type(e).__name__
    return result

def run(production=False):
    report=dict(version='13.3',errors=[],samples=[],candidates=[],coverage_verified=False,access_permission_verified=False,robots_allowed=False)
    session=requests.Session(); session.headers['User-Agent']=AGENT
    def get(url):
        r=session.get(url,timeout=(5,15),allow_redirects=False)
        if r.status_code!=200: raise RuntimeError('HTTP '+str(r.status_code))
        if len(r.content)>5_000_000: raise RuntimeError('response too large')
        return r.text
    try:
        raw=get(BASE+'/robots.txt')
        if not re.search(r'^\s*User-agent\s*:',raw,re.M|re.I): raise RuntimeError('robots policy unavailable or invalid')
        rp=RobotFileParser(); rp.parse(raw.splitlines())
        if not rp.can_fetch(AGENT,LIST): raise RuntimeError('robots disallows listing')
        report['robots_allowed']=True
        delay=max(2,rp.crawl_delay(AGENT) or 0)
        time.sleep(delay); candidates=discover(get(LIST)); report['candidates']=list(candidates)
        if not candidates: raise RuntimeError('no recognized vacancy links; layout review needed')
        seen=set()
        for url,hint in list(candidates.items())[:30]:
            if not rp.can_fetch(AGENT,url): raise RuntimeError('robots disallows detail')
            time.sleep(delay); item=parse(get(url),url,hint,production=production)
            if item['job_id'] not in seen: report['samples'].append(item); seen.add(item['job_id'])
    except Exception as e: report['errors'].append(str(e)[:250])
    finally: session.close()
    report['unique_ids']=len(report['samples']); return report

def fetch_fortiss():
    import os, logging
    if os.getenv('FORTISS_ACCESS_CONFIRMED') != '1':
        logging.getLogger(__name__).warning('fortiss skipped: access confirmation required')
        return []
    report=run(production=True)
    if report['errors']: logging.getLogger(__name__).warning('fortiss: %s', report['errors'])
    return report['samples']

def self_test():
    u=BASE+'/en/career/masters-thesis-test'
    assert list(discover('<a href="'+u+'">Test</a><a href="https://evil.example/en/career/masters-thesis-test">Bad</a>'))==[u]
    html='<h1>Master’s thesis Test</h1><p>'+('Research in machine learning. '*10)+'</p><h3>Your profile</h3><p>Master student</p><p>Direct collaboration with industrial partners</p><p>Not remunerated</p><h2>Have we piqued your interest?</h2><p>Job ID: TEST-01</p>'
    d=parse(html,u,'Test'); assert d['job_id']=='TEST-01' and d['master_thesis'] and d['industry_evidence'] and d['payment_evidence']
    assert resolve_title('Master’s thesis Wrong','Master’s thesis Semantic-aware routing for industrial IoT')[1]
    assert resolve_title('Master’s thesis Wrong','Read more')[0]=='Master’s thesis Wrong'
    assert workplace(['Location: Munich'])==('Munich, Germany','Location: Munich')
    assert workplace(['Headquarters in Munich'])[0]=='Germany'
    assert payment_status(['Not remunerated'])=='unpaid'
    assert payment_status(['No salary'])=='unpaid'
    assert payment_status(['Monthly stipend'])=='paid'
    assert payment_status(['Not remunerated','Monthly stipend'])=='conflicting'
    assert payment_status(['Payment details on request'])=='unknown'
    assert d['payment_status']=='unpaid'
    print('12 synthetic checks passed')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--diagnostic',action='store_true'); p.add_argument('--self-test',action='store_true'); p.add_argument('--access-confirmed',action='store_true',help='Use only after confirming site permits automated retrieval')
    a=p.parse_args()
    if a.self_test: self_test()
    elif a.diagnostic:
        if not a.access_confirmed: report=dict(version='13.3',errors=['Automated access permission not confirmed; no requests made'],samples=[],candidates=[],coverage_verified=False,access_permission_verified=False,unique_ids=0)
        else: report=run(); report['access_confirmation']='user_confirmed'
        Path('fortiss_diagnostic.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8'); print('Unique IDs:',report['unique_ids'],'Errors:',report['errors'])
    else: p.print_help()
