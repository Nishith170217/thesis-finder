"""V17.2.3 standalone, read-only Cyber Valley diagnostic. No production changes."""
import argparse, csv, datetime as dt, hashlib, json, re, time, unittest
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qsl, urlencode
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup

BASE='https://cyber-valley.de/career/'
UA='ThesisAssistant-CyberValley/17.2.3'
JOB=re.compile(r'/job/[a-zA-Z0-9-]+/?$')
STUDENT=r'working student|student assistant|internship|werkstudent|praktikum|hilfskraft|\bhiwi\b'
MASTER=r'master(?:[’\']s)?[ -]*(?:thesis|arbeit)|masterarbeit|bachelor\s*/\s*master\s+thesis'
BACHELOR=r'bachelor(?:[’\']s)?[ -]*(?:thesis|arbeit)'
PRO=r'\bphd\b|postdoc|doctoral|doktorand|scientific director|research engineer\b'
TOPICS={'XAI':r'explainab\w*|interpretabil\w*|interpretable|\bxai\b','computer vision':r'computer vision|image segmentation|3d reconstruction','deep learning':r'deep learning|neural networks','trustworthy AI':r'trustworthy|robustness|model reliability','machine learning':r'machine learning','foundation models':r'foundation models|large language models','AI agents':r'\bai agents?\b','Python':r'\bpython\b','PyTorch':r'\bpytorch\b'}
def clean(s): return ' '.join(s.split())
def canonical(u):
    p=urlsplit(u); return urlunsplit((p.scheme.lower(),p.netloc.lower(),p.path.rstrip('/') or '/',urlencode(sorted((k,v) for k,v in parse_qsl(p.query) if not k.lower().startswith('utm_') and k.lower() not in ('ref','fbclid','gclid'))),''))
def local(u):
    p=urlsplit(u); return p.scheme=='https' and p.netloc=='cyber-valley.de'
def job_url(u): return local(u) and bool(JOB.fullmatch(urlsplit(u).path)) and not urlsplit(u).query

def discover(html,url=BASE):
    s=BeautifulSoup(html,'html.parser'); jobs={}; nexts=set()
    for a in s.select('a[href]'):
        u=urljoin(url,a['href']); label=clean(a.get_text(' ',strip=True))
        if job_url(u) and label: jobs.setdefault(canonical(u),label)
        if local(u) and urlsplit(u).path.startswith('/career/') and ('next' in a.get('rel',[]) or label.lower() in ('next','next page','nächste seite')): nexts.add(u)
    return jobs, sorted(nexts)

def date_value(s):
    for fmt in ('%B %d, %Y','%d %B %Y','%Y-%m-%d','%d.%m.%Y'):
        try: return dt.datetime.strptime(s.strip(),fmt).date().isoformat()
        except ValueError: pass
    return None

def parse(html,url,title_hint='',today=None,production=False):
    s=BeautifulSoup(html,'html.parser'); h=s.find('h1')
    if not h: raise ValueError('missing_title')
    title=clean(h.get_text(' ',strip=True)); lines=[clean(x) for x in s.stripped_strings]; lines=lines[lines.index(title):] if title in lines else []
    if not lines: raise ValueError('missing_detail')
    for i,x in enumerate(lines):
        if x=='Cyber Valley Newsletter': lines=lines[:i]; break
    text='\n'.join(lines); head=' '.join(lines[:12]); employer=lines[1] if len(lines)>1 and lines[1] not in ('info','location_on') else None
    def after(label):
        try: return lines[lines.index(label)+1]
        except (ValueError,IndexError): return ''
    added=date_value(after('Job added on')); deadline=date_value(after('Applications ending on')); location=after('location_on') or None
    master=bool(re.search(MASTER,title,re.I)); bachelor=bool(re.search(BACHELOR,title,re.I)); student=bool(re.search(STUDENT,head,re.I)); professional=bool(re.search(PRO,title,re.I))
    category='direct_thesis' if master else 'student_alternative' if student and not bachelor and not professional else 'excluded'
    if professional: category='excluded'
    today=today or dt.date.today(); expired=bool(deadline and dt.date.fromisoformat(deadline)<today)
    closed=bool(re.search(r'\b(?:applications closed|position filled|no longer accepting applications|stelle besetzt)\b',text,re.I))
    links=[]
    for a in s.select('a[href]'):
        if re.search(r'apply now|jetzt bewerben',a.get_text(' ',strip=True),re.I):
            u=urljoin(url,a['href']); p=urlsplit(u)
            if p.scheme=='https' and p.hostname and not p.username and not p.password: links.append(urlunsplit((p.scheme,p.netloc,p.path,'','')))
    def evidence(pattern): return [clean(x)[:220] for x in lines if re.search(pattern,x,re.I)][:3]
    industry=evidence(r'venture-backed|deep-tech company|industry partner|industrial partner|industrial collaboration|industriepartner')
    unpaid=evidence(r'\bunpaid\b|unvergütet|nicht vergütet'); paid=evidence(r'\bpaid\b|compensation|remuneration|vergütung')
    age=(today-dt.date.fromisoformat(added)).days if added else None
    freshness='unknown' if age is None or age<0 else 'fresh' if age<=30 else 'recent' if age<=90 else 'aging' if age<=180 else 'old' if age<=365 else 'potentially_outdated'
    matches=[k for k,p in TOPICS.items() if re.search(p,text,re.I)]
    technical=[k for k in matches if k not in ('Python','PyTorch')]
    return dict(**({"description":text} if production else {}),url=canonical(url),job_id=hashlib.sha256(canonical(url).encode()).hexdigest()[:20],title=title,listing_title=title_hint,employer=employer,location=location,source='Cyber Valley',category=category,degree_status='master_eligible' if master else 'non_master' if bachelor else 'unknown',degree_check_required=not master,description_length=len(text),portal_added_date=added,publication_date=None,listing_age_days=age,freshness_status=freshness,application_deadline=deadline,availability_status='closed' if closed or expired else 'unconfirmed',payment_status=payment_class(unpaid,paid),payment_evidence=unpaid or paid,industry_evidence=industry,**destinations(url,links),matching_review=matches,technical_relevance='topic_match' if technical else 'skill_only_review' if matches else 'no_match',eligible=category!='excluded' and not expired and not closed)

def external_id(u):
    try: p=urlsplit(u)
    except ValueError: return None
    if p.scheme != 'https' or p.netloc.lower() != 'jobs.is.mpg.de': return None
    m=re.fullmatch(r'/(?:en/|de/)?jobposting/([a-fA-F0-9]{40,41})(?:/apply)?/?',p.path)
    return 'jobs.is.mpg.de:'+m.group(1).lower() if m else None

def destinations(url,links):
    external=sorted({u for u in links if not local(u) and urlsplit(u).hostname != 'www.cyber-valley.de'})
    return dict(external_application_urls=[u for u in external if urlsplit(u).path.rstrip('/')],
                employer_homepage_urls=[u for u in external if not urlsplit(u).path.rstrip('/')],
                external_vacancy_ids=sorted({k for u in external if (k:=external_id(u))}))

def payment_class(unpaid,paid):
    if unpaid: return 'unpaid'
    if any(re.search(r'\bpaid\s+(?:initial\s+)?(?:[\w-]+\s+){0,4}(?:contract|internship|position)\b',x,re.I) and not re.search(r'\b(?:not|unpaid|may|might|if)\b',x,re.I) for x in paid): return 'paid_explicit'
    return 'payment_mentioned_unverified' if paid else 'unknown'

def load_existing(path):
    meta=dict(status='not_requested',rows=0,usable_urls=0)
    if path is None: return [],meta
    try:
        with path.open(encoding='utf-8-sig',newline='') as f:
            reader=csv.DictReader(f,strict=True)
            if not reader.fieldnames or not {'url','title'}.issubset(reader.fieldnames): raise ValueError('missing_columns')
            rows=list(reader)
            if any(None in r or any(v is None for v in r.values()) for r in rows): raise ValueError('malformed_rows')
        meta.update(status='loaded',rows=len(rows),usable_urls=sum(bool(r.get('url','').strip()) for r in rows))
        return rows,meta
    except (OSError,UnicodeError,csv.Error,ValueError) as e:
        meta.update(status='failed',error=type(e).__name__); return [],meta

def duplicate_review(row,existing):
    norm=lambda x: re.sub(r'[^\w]+',' ',(x or '').casefold()).strip()
    for old in existing:
        u=old.get('url','');
        if u and external_id(u) and external_id(u) in row.get('external_vacancy_ids',[]): return 'external_vacancy_id'
        if u and external_id(u) and external_id(u)==external_id(row['url']): return 'external_vacancy_id'
        if u and canonical(u)==row['url']: return 'exact_url'
    for old in existing:
        if norm(old.get('title'))==norm(row['title']) and norm(row['employer']) and norm(old.get('company') or old.get('employer') or old.get('organization'))==norm(row['employer']): return 'employer_title_review'
    return 'no_match_found'

class Client:
    def __init__(self):
        self.s=requests.Session(); self.s.trust_env=False; self.s.headers['User-Agent']=UA; self.last=0; self.delay=2; self.end=time.monotonic()+300; self.robots=None
    def get(self,u,limit=3_000_000):
        if not local(u): raise ValueError('host_denied')
        if self.robots is not None and not self.robots.can_fetch(UA,u): raise ValueError('robots_denied')
        time.sleep(max(0,self.delay-(time.monotonic()-self.last)))
        if time.monotonic()>self.end: raise ValueError('budget_exhausted')
        self.last=time.monotonic()
        with self.s.get(u,timeout=(5,15),allow_redirects=False,stream=True) as r:
            if r.status_code!=200: raise ValueError('HTTP_'+str(r.status_code))
            data=bytearray()
            for chunk in r.iter_content(16384):
                data.extend(chunk)
                if len(data)>limit or time.monotonic()>self.end: raise ValueError('response_limit')
            return data.decode('utf-8',errors='replace')
    def check(self):
        text=self.get('https://cyber-valley.de/robots.txt',500_000)
        if '<html' in text.lower(): raise ValueError('invalid_robots')
        rp=RobotFileParser(); rp.parse(text.splitlines()); self.robots=rp
        rate=rp.request_rate(UA) or rp.request_rate('*'); self.delay=max(2,rp.crawl_delay(UA) or 0,rate.seconds/rate.requests if rate and rate.requests else 0)
        if self.delay>60: raise ValueError('crawl_delay_too_long')

def diagnostic(confirmed=False,existing=(),comparison=None,production=False):
    r=dict(version='17.2.3',errors=[],pages=[],samples=[],coverage_verified=False,access_permission_verified=False,access_confirmation='user_confirmed' if confirmed else 'not_confirmed',robots_allowed=False,unprocessed=0)
    r['existing_csv_comparison']=comparison or dict(status='provided_in_memory' if existing else 'not_requested',rows=len(existing))
    if not confirmed: r['errors'].append('access_confirmation_required'); return r
    c=Client(); jobs={}; pending=[BASE]; seen=set()
    try:
        c.check(); r['robots_allowed']=c.robots.can_fetch(UA,BASE)
        while pending and len(seen)<10:
            u=pending.pop(0)
            if u in seen: continue
            found,nxt=discover(c.get(u),u); seen.add(u); jobs.update(found); pending.extend(x for x in nxt if x not in seen and x not in pending); r['pages'].append(dict(url=u,links=len(found),next_links=nxt))
        r['stop_reason']='page_limit' if pending else 'no_unvisited_explicit_next'
        r['unprocessed']=len(jobs)
        for u,t in list(jobs.items())[:40]:
            row=parse(c.get(u+'/'),u,t,production=production); row['duplicate_review']=duplicate_review(row,existing) if r['existing_csv_comparison']['status'] in ('loaded','provided_in_memory') else 'not_checked'; r['samples'].append(row); r['unprocessed']-=1
    except (requests.RequestException,ValueError) as e: r['errors'].append(str(e) if isinstance(e,ValueError) else type(e).__name__); r['unprocessed']=len(jobs)-len(r['samples'])
    finally: c.s.close()
    return r

class Tests(unittest.TestCase):
    def fixture(self,title='AI Research Engineering',category='Working Student',extra=''):
        return f'<h1>{title}</h1><p>Example GmbH</p><p>info</p><p>{category}</p><p>location_on</p><p>Tübingen</p><p>Job added on</p><p>December 1, 2026</p><p>Python and computer vision</p>{extra}<a href="https://example.com/apply?token=x">Apply now</a><h2>Cyber Valley Newsletter</h2>'
    def row(self,*a): return parse(self.fixture(*a),BASE+'x',today=dt.date(2027,1,1))
    def test_discovery(self): self.assertEqual(len(discover('<a href="/job/abc/">A</a><a href="/job/abc">A</a><a href="https://evil.com/job/a/">B</a>')[0]),1)
    def test_next(self): self.assertEqual(discover('<a rel="next" href="/career/page/2/">Next</a>')[1],['https://cyber-valley.de/career/page/2/'])
    def test_student(self): self.assertEqual(self.row()['category'],'student_alternative')
    def test_master(self): self.assertEqual(self.row('Master Thesis','Staff')['category'],'direct_thesis')
    def test_bachelor(self): self.assertFalse(self.row('Bachelor Thesis')['eligible'])
    def test_phd(self): self.assertFalse(self.row('PhD candidate')['eligible'])
    def test_staff(self): self.assertFalse(self.row('Engineer','Staff')['eligible'])
    def test_deadline(self): self.assertFalse(self.row('Master Thesis','Staff','<p>Applications ending on</p><p>2026-12-31</p>')['eligible'])
    def test_metadata(self): self.assertEqual((self.row()['employer'],self.row()['portal_added_date'],self.row()['location']),('Example GmbH','2026-12-01','Tübingen'))
    def test_matching(self): self.assertIn('computer vision',self.row()['matching_review'])
    def test_external(self): self.assertEqual(self.row()['external_application_urls'],['https://example.com/apply'])
    def test_gate(self): self.assertEqual(diagnostic()['errors'],['access_confirmation_required'])
    def test_duplicate(self): self.assertEqual(duplicate_review(self.row(),[{'url':self.row()['url']+'?utm_source=x'}]),'exact_url')
    def test_industry(self): self.assertTrue(self.row('Master Thesis','Staff','<p>industrial partner</p>')['industry_evidence'])
    def test_unpaid(self): self.assertEqual(self.row('Master Thesis','Staff','<p>unpaid thesis</p>')['payment_status'],'unpaid')
    def test_host(self): self.assertFalse(local('https://cyber-valley.de@evil.com/job/a/'))
    def test_robots(self):
        c=Client(); c.robots=RobotFileParser(); c.robots.parse(['User-agent: *','Disallow: /']);
        with self.assertRaisesRegex(ValueError,'robots_denied'): c.get(BASE)
        c.s.close()

    def test_paid_contract(self):
        self.assertEqual(self.row('AI Research Engineering','Internship','<p>They offer a paid initial three-month contract.</p>')['payment_status'],'paid_explicit')
    def test_payment_ambiguous(self):
        self.assertEqual(payment_class([],['Compensation']), 'payment_mentioned_unverified')
        self.assertEqual(payment_class([],['not a paid contract']), 'payment_mentioned_unverified')
        self.assertEqual(payment_class(['unpaid'],['paid contract']), 'unpaid')
    def test_relevance_separate(self):
        html=self.fixture('Founders Office').replace('Python and computer vision','Fundraising and sales')
        row=parse(html,BASE+'x'); self.assertTrue(row['eligible']); self.assertEqual(row['technical_relevance'],'no_match')
        row=parse(html.replace('Fundraising and sales','Python'),BASE+'x'); self.assertEqual(row['technical_relevance'],'skill_only_review')
    def test_homepage_and_self(self):
        d=destinations(BASE,[BASE,'https://www.yugenspace.com/']); self.assertEqual(d['external_application_urls'],[]); self.assertEqual(d['employer_homepage_urls'],['https://www.yugenspace.com/'])
        row=self.row(); row.update(d); self.assertEqual(duplicate_review(row,[{'url':'https://www.yugenspace.com/'}]),'no_match_found')
    def test_external_id(self):
        u='https://jobs.is.mpg.de/en/jobposting/'+'a'*40+'/apply'; row=self.row(); row.update(destinations(BASE,[u])); self.assertEqual(duplicate_review(row,[{'url':u.replace('/en/','/').replace('/apply','')+'?ref=x'}]),'external_vacancy_id')
        self.assertIsNone(external_id(u.replace('jobs.is.mpg.de','evil.com')))
    def test_csv_status(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.csv'; self.assertEqual(load_existing(p)[1]['status'],'failed')
            p.write_text('title,url,company\nA,https://example.com/a,X\n'); rows,meta=load_existing(p); self.assertEqual((meta['status'],meta['rows'],meta['usable_urls']),('loaded',1,1)); self.assertEqual(diagnostic(False,rows,meta)['existing_csv_comparison'],meta)
            p.write_text('wrong\nA\n'); self.assertEqual(load_existing(p)[1]['status'],'failed')
    def test_exact_before_fuzzy(self):
        row=self.row(); self.assertEqual(duplicate_review(row,[{'title':row['title'],'company':row['employer']},{'url':row['url']}]),'exact_url')

    def test_live_id_41(self):
        ident='2d91899ebd28155f3440810ba47d0192316c0f9f0'
        u='https://jobs.is.mpg.de/en/jobposting/'+ident+'/apply'
        self.assertEqual(len(ident),41)
        row=self.row(); row.update(destinations(BASE,[u]))
        self.assertEqual(row['external_vacancy_ids'],['jobs.is.mpg.de:'+ident])
        self.assertEqual(duplicate_review(row,[{'url':'https://jobs.is.mpg.de/jobposting/'+ident}]),'external_vacancy_id')
    def test_id_variants(self):
        for ident in ('a'*40,'B'*41):
            for lang in ('','en/','de/'):
                for suffix in ('','/','/apply','/apply/'):
                    with self.subTest(ident=ident,lang=lang,suffix=suffix):
                        self.assertEqual(external_id('https://jobs.is.mpg.de/'+lang+'jobposting/'+ident+suffix+'?ref=x#top'),'jobs.is.mpg.de:'+ident.lower())
    def test_invalid_id_lengths_and_paths(self):
        for path in ('jobposting/'+'a'*39,'jobposting/'+'a'*42,'jobposting/'+'g'*41,'jobposting/'+'a'*41+'/other','fr/jobposting/'+'a'*41):
            self.assertIsNone(external_id('https://jobs.is.mpg.de/'+path))
    def test_invalid_id_hosts(self):
        for base in ('http://jobs.is.mpg.de','https://jobs.is.mpg.de.evil.com','https://jobs.is.mpg.de@evil.com','https://user@jobs.is.mpg.de','https://jobs.is.mpg.de:443','https://[broken'):
            self.assertIsNone(external_id(base+'/jobposting/'+'a'*41))
    def test_homepage_no_id(self):
        for u in ('https://jobs.is.mpg.de/','https://www.yugenspace.com/'):
            self.assertIsNone(external_id(u))
            row=self.row(); row.update(destinations(BASE,[u]))
            self.assertEqual(row['external_vacancy_ids'],[])
            self.assertEqual(duplicate_review(row,[{'url':u}]),'no_match_found')

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--self-test',action='store_true'); p.add_argument('--diagnostic',action='store_true'); p.add_argument('--access-confirmed',action='store_true'); p.add_argument('--existing-csv',type=Path); a=p.parse_args()
    if a.self_test: unittest.main(argv=['cybervalley.py'],verbosity=2)
    elif a.diagnostic:
        existing,comparison=load_existing(a.existing_csv)
        report=diagnostic(a.access_confirmed,existing,comparison); Path('cybervalley_diagnostic.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8'); print(f"Cyber Valley diagnostic saved: {len(report['samples'])} processed; {len(report['errors'])} errors")
    else: p.print_help()
