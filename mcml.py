"""V17.4.3 standalone MCML diagnostic. No production imports or writes."""
import argparse,csv,datetime as dt,hashlib,json,re,time,unittest
from pathlib import Path
from urllib.parse import urlsplit,urljoin,urlunsplit,parse_qsl,urlencode
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup
import pymupdf
VERSION='17.4.3'
BASE='https://mcml.ai/opportunities/for-job-candidates/'
GROUP='https://cvg.cit.tum.de/jobs'
PROJECTS='https://cvg.cit.tum.de/teaching/open_projects'
UA='ThesisAssistant-MCML/17.4.3'
HOSTS={'mcml.ai','cvg.cit.tum.de'}
MASTER=r'\bmaster(?:[’\']s)?[ /-]*(?:thes[ie]s|arbeit)|masterarbeit|master/bachelor theses'
STUDENT=r'student assistants?|working students?|\bhiwi\b|research internship|werkstudent|hilfskraft'
PRO=r'\bphd\b|postdoc|doctoral|doktorand'
TOPICS={'XAI':r'explainab\w*|interpretabil\w*|interpretable|\bxai\b','computer vision':r'computer vision|3d reconstruction|image segmentation','deep learning':r'deep learning|neural networks','trustworthy AI':r'trustworthy|robustness|uncertainty estimation|calibration','machine learning':r'machine learning','foundation models':r'foundation models|large language models','AI agents':r'\bai agents?\b|embodied AI','representation learning':r'representation learning','Python':r'\bpython\b','PyTorch':r'\bpytorch\b'}
def clean(s): return ' '.join(s.split())
def redact(s): return re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', '[email redacted]',s)
def canonical(u):
 p=urlsplit(u); return urlunsplit((p.scheme.lower(),p.netloc.lower(),p.path.rstrip('/') or '/',urlencode(sorted((k,v) for k,v in parse_qsl(p.query) if not k.lower().startswith('utm_') and k.lower() not in ('ref','fbclid','gclid'))),''))
def allowed(u):
 p=urlsplit(u); return p.scheme=='https' and p.netloc in HOSTS and not p.query and not p.fragment

def external_id(u):
 p=urlsplit(u)
 if p.scheme!='https' or p.netloc not in {'jobs.is.mpg.de','job-portal.lmu.de'}: return None
 m=re.fullmatch(r'/(?:en/|de/)?jobposting/([a-fA-F0-9]{40,41})(?:/apply)?/?',p.path)
 return p.netloc+':'+m[1].lower() if m else None

def sections(html,heading):
 s=BeautifulSoup(html,'html.parser'); h=next((x for x in s.find_all(['h1','h2','h3']) if clean(x.get_text(' ',strip=True)).casefold()==heading.casefold()),None)
 if h is None: raise ValueError('section_missing')
 result=[]; current=None
 for el in h.find_all_next(['h1','h2','h3','h4','p','li','a']):
  if el.name in ('h1','h2') and int(el.name[1])<=int(h.name[1]): break
  if el.name in ('h3','h4'):
   current={'title':clean(el.get_text(' ',strip=True)),'parts':[],'links':[]}; result.append(current)
  elif current is not None:
   if el.name=='a' and el.get('href'): current['links'].append(el['href'])
   elif el.name in ('p','li'): current['parts'].append(clean(el.get_text(' ',strip=True)))
 return result

def deadline(text):
 m=re.search(r'(?:deadline\s*[: ]|\bby\s+|apply before\s+)(\d{4}-\d{2}-\d{2}|[A-Z][a-z]+ \d{1,2}, \d{4}|\d{1,2}\.\d{1,2}\.\d{4})',text,re.I)
 if m:
  for fmt in ('%Y-%m-%d','%B %d, %Y','%d.%m.%Y'):
   try:return dt.datetime.strptime(m[1],fmt).date().isoformat()
   except ValueError:pass
 return None

def location_review(title,text):
 # Institutional names alone are not workplace evidence.
 for m in re.finditer(r'(?:location|workplace|standort|arbeitsort|based in|located in|work in)\s*[:–-]?\s*(Munich|München|Garching|Tübingen|Martinsried|Freising)\b',text,re.I):
  return m[1],redact(m[0])
 return None,None

def identity(row):
 ids=row.get('external_vacancy_ids',[])
 if ids:return ids[0]
 return 'mcml:'+row['job_id']

def group_restrictions(text):
 pattern=r'(?:only available for students of TU München|TUM students only|only (?:for )?(?:students enrolled at|students of) (?:TUM|LMU)|must be enrolled at (?:TUM|LMU)|only (?:open|available) to (?:TUM|LMU) students|only (?:TUM|LMU) students)'
 return list(dict.fromkeys(m[0] for m in re.finditer(pattern,text,re.I)))

def enrollment_review(row):
 # External-university applicant; group policies are not vacancy-specific proof.
 if row.get('enrollment_restriction'):return 'individual_restriction_review'
 if row.get('group_enrollment_restrictions') or any(p.get('restrictions') for p in row.get('related_group_policies',[])):return 'group_restriction_review'
 return 'unknown'

def group_topics(html,url,stats=None):
 soup=BeautifulSoup(html,'html.parser'); main=soup.find('main') or soup.find('article') or soup
 for el in main.select('nav,aside,footer,header,script,style'):el.decompose()
 restrictions=group_restrictions(clean(main.get_text(' ',strip=True)))
 d=dict(tables=len(main.find_all('table')),matrix_tables=0,matrix_rows=0,master_yes=0,master_no=0,master_unknown=0,general_rows=0,empty_rejected=0,topics=0,truncated=False)
 rows=[];seen=set();blocks=[]
 for table in main.find_all('table'):
  trs=[tr for tr in table.find_all('tr') if tr.find_parent('table') is table]
  # The published table has Project, Advisor, Suitable as (IDP GR BT MT), Prerequisites.
  matrix=any(re.search(r'\bIDP\s+GR\s+BT\s+MT\b',clean(tr.get_text(' ',strip=True)),re.I) for tr in trs)
  if matrix:d['matrix_tables']+=1
  for tr in trs:
   cells=tr.find_all('td',recursive=False)
   if len(cells)<2:continue
   title=clean(cells[0].get_text(' ',strip=True))
   if matrix:
    if re.match(r'general topics|project$',title,re.I):d['general_rows']+=1;continue
    d['matrix_rows']+=1
    if len(cells)!=7 or any(c.get('colspan','1')!='1' or c.get('rowspan','1')!='1' for c in cells):d['master_unknown']+=1;continue
    mark=clean(cells[5].get_text(' ',strip=True))
    if not mark:mark=clean(' '.join(str(x.get('alt','')) for x in cells[5].find_all('img')))
    if mark in ('❌','✗','✘','×','No','no','✖'):d['master_no']+=1;continue
    if mark not in ('✅','✓','✔','Yes','yes','☑'):d['master_unknown']+=1;continue
    d['master_yes']+=1
    body=clean(cells[6].get_text(' ',strip=True));blocks.append((title,body,tr,'MT column: '+mark,cells[0:2]))
   else:blocks.append((title,clean(' '.join(c.get_text(' ',strip=True) for c in cells[1:])),tr,None,cells))
 for h in main.find_all(['h2','h3','h4','h5']):
  if h.find_parent('table'):continue
  parts=[];nodes=[h]
  for sib in h.next_siblings:
   if getattr(sib,'name',None) in ('h1','h2','h3','h4','h5'):break
   if getattr(sib,'name',None) in ('p','ul','ol'):parts.append(sib.get_text(' ',strip=True));nodes.append(sib)
  blocks.append((clean(h.get_text(' ',strip=True)),clean(' '.join(parts)),h,None,nodes))
 for title,body,node,evidence,nodes in blocks:
  if not title or re.search(PRO,title,re.I) or not (evidence or re.search(MASTER,title+' '+body,re.I)):continue
  if not body:d['empty_rejected']+=1;continue
  if title.casefold() in seen or len(title)>250:continue
  general=bool(re.fullmatch(r'(?:master/bachelor theses|master theses|master thesis|open student projects|student projects|thesis opportunities)',title,re.I))
  if len(rows)>=40:d['truncated']=True;break
  seen.add(title.casefold())
  row=record(title,body,url,provenance='research_enquiry',employer='TUM')
  row['topic_degree_evidence']=evidence or 'explicit_master_mention';row['group_enrollment_restrictions']=restrictions
  row['enquiry_kind']='general_supervision' if general else 'individual_topic'
  if general:row['matching_review']=[];row['technical_relevance']='not_assessed'
  else:row['degree_status']='master_eligible'
  links=[]
  for n in nodes:
   for link in n.find_all('a',href=True):
    dest=urljoin(url,link['href']);parts=urlsplit(dest)
    if parts.scheme=='https' and parts.hostname and not parts.username and not parts.password and dest!=url and dest not in links:links.append(dest)
  row['project_reference_urls']=links
  row['enrollment_compatibility']=enrollment_review(row)
  rows.append(row)
 d['topics']=sum(x['enquiry_kind']=='individual_topic' for x in rows)
 if stats is not None:stats.update(d)
 return rows,restrictions

def record(title,text,url,links=(),provenance='current_listing',today=None,employer=None,publication=None):
 today=today or dt.date.today(); text=clean(text); combined=title+' '+text
 category='excluded' if re.search(PRO,title,re.I) else 'direct_thesis' if re.search(MASTER,title,re.I) else 'student_alternative' if re.search(STUDENT,title,re.I) else 'excluded'
 if provenance=='research_enquiry': category='research_enquiry'
 if provenance=='historical': category='historical_review'
 due=deadline(text); closed=bool(due and due<today.isoformat()) or bool(re.search(r'position filled|applications closed|no longer accepting applications',text,re.I))
 restriction=re.search(r'(?:only available for students of TU München|TUM students only|only (?:for )?(?:students enrolled at|students of) (?:TUM|LMU)|must be enrolled at (?:TUM|LMU))',text,re.I)
 matches=[k for k,p in TOPICS.items() if re.search(p,combined,re.I)]
 urls=sorted({urljoin(url,l) for l in links if urlsplit(urljoin(url,l)).scheme=='https' and not urlsplit(urljoin(url,l)).username and urlsplit(urljoin(url,l)).hostname and canonical(urljoin(url,l))!=canonical(url)})
 external=[u for u in urls if urlsplit(u).hostname not in HOSTS and urlsplit(u).path.rstrip('/')]
 evidence=lambda p:[redact(m.group(0))[:220] for m in re.finditer(p,text,re.I)][:5]
 industry=evidence(r'[^.!?]{0,80}(?:industrial partner|industry partner|industrial collaboration|MTU Aero Engines)[^.!?]{0,100}')
 unpaid=evidence(r'\bunpaid\b|unvergütet|nicht vergütet'); paid=evidence(r'TUM-standard compensation|\bpaid (?:position|internship|contract)\b')
 age=(today-dt.date.fromisoformat(publication)).days if publication else None
 fresh='unknown' if age is None or age<0 else 'fresh' if age<=30 else 'recent' if age<=90 else 'aging' if age<=180 else 'old' if age<=365 else 'potentially_outdated'
 row=dict(source='MCML',title=title,url=url,job_id=hashlib.sha256((canonical(url)+'|'+title.casefold()).encode()).hexdigest()[:20],employer=employer,location=None,category=category,provenance=provenance,degree_status='master_eligible' if category=='direct_thesis' else 'unknown',degree_check_required=True,enrollment_restriction=restriction[0] if restriction else None,eligible=category in ('direct_thesis','student_alternative') and not closed and not restriction,availability_status='closed' if closed else 'unconfirmed',publication_date=publication,listing_age_days=age,freshness_status=fresh,application_deadline=due,description_length=len(text),payment_status='unpaid' if unpaid else 'paid_explicit' if paid else 'unknown',payment_evidence=unpaid or paid,industry_evidence=industry,matching_review=matches,technical_relevance='topic_match' if set(matches)-{'Python','PyTorch'} else 'skill_only_review' if matches else 'no_match',external_application_urls=external,external_vacancy_ids=sorted({k for u in external if (k:=external_id(u))}),employer_homepage_urls=[u for u in urls if urlsplit(u).hostname not in HOSTS and not urlsplit(u).path.rstrip('/')])

 row['location'],row['location_evidence']=location_review(title,text)
 row['vacancy_identity']=identity(row)
 return row

def pdf_text(data):
 with pymupdf.open(stream=data,filetype='pdf') as doc:
  if doc.page_count>20 or doc.needs_pass: raise ValueError('pdf_limit_or_encrypted')
  text='\n'.join(p.get_text() for p in doc)
  if len(text.strip())<80: raise ValueError('pdf_text_insufficient')
  return text

def load_existing(path):
 if not path:return [],{'status':'not_requested','rows':0}
 try:
  with open(path,encoding='utf-8-sig',newline='') as f:
   r=csv.DictReader(f,strict=True)
   if not {'url','title'}.issubset(r.fieldnames or []):raise ValueError('missing_columns')
   rows=list(r)
   if any(None in x or None in x.values() for x in rows):raise ValueError('malformed_rows')
  return rows,{'status':'loaded','rows':len(rows),'usable_urls':sum(bool(x['url']) for x in rows)}
 except (OSError,ValueError,csv.Error) as e:return [],{'status':'failed','error':type(e).__name__,'rows':0}
def duplicate(row,rows):
 norm=lambda x:re.sub(r'[^\w]+',' ',(x or '').casefold()).strip()
 for old in rows:
  u=old.get('url',''); k=external_id(u)
  if k and k in row['external_vacancy_ids']:return 'external_vacancy_id'
  if old.get('vacancy_identity') and old['vacancy_identity']==row.get('vacancy_identity'):return 'vacancy_identity'
  if u and canonical(u)==canonical(row['url']) and norm(old.get('title'))==norm(row['title']):return 'exact_url_title'
 for old in rows:
  if row['employer'] and norm(old.get('company') or old.get('employer'))==norm(row['employer']) and norm(old.get('title'))==norm(row['title']):return 'employer_title_review'
 return 'no_match_found'

class Client:
 def __init__(self):
  self.s=requests.Session(); self.s.trust_env=False; self.s.headers['User-Agent']=UA; self.last=0; self.end=time.monotonic()+300; self.rules={}; self.delay={}
 def raw(self,u,limit):
  if not allowed(u):raise ValueError('host_denied')
  host=urlsplit(u).netloc; time.sleep(max(0,self.delay.get(host,2)-(time.monotonic()-self.last)))
  if time.monotonic()>self.end:raise ValueError('budget_exhausted')
  self.last=time.monotonic()
  with self.s.get(u,timeout=(5,15),stream=True,allow_redirects=False) as r:
   if r.status_code!=200:raise ValueError('HTTP_'+str(r.status_code))
   data=bytearray()
   for chunk in r.iter_content(16384):
    data.extend(chunk)
    if len(data)>limit or time.monotonic()>self.end:raise ValueError('response_limit')
   return bytes(data)
 def get(self,u,limit=3_000_000):
  if not allowed(u):raise ValueError('host_denied')
  host=urlsplit(u).netloc
  if host not in self.rules:
   txt=self.raw('https://'+host+'/robots.txt',500_000).decode('utf-8','replace')
   if '<html' in txt.lower() or not re.search(r'^\s*user-agent\s*:',txt,re.M|re.I):raise ValueError('invalid_robots')
   rp=RobotFileParser();rp.parse(txt.splitlines()); rate=rp.request_rate(UA) or rp.request_rate('*'); delay=max(2,rp.crawl_delay(UA) or 0,rate.seconds/rate.requests if rate and rate.requests else 0)
   if delay>60:raise ValueError('crawl_delay_too_long')
   self.rules[host]=rp;self.delay[host]=delay
  if not self.rules[host].can_fetch(UA,u):raise ValueError('robots_denied')
  return self.raw(u,limit)

def diagnostic(confirmed=False,groups=False,existing=(),comparison=None,production=False):
 r=dict(version=VERSION,errors=[],pages=[],samples=[],research_enquiries=[],group_enrollment_policies=[],coverage_verified=False,access_permission_verified=False,access_confirmation='user_confirmed' if confirmed else 'not_confirmed',existing_csv_comparison=comparison or {'status':'not_requested'},unprocessed=0)
 if not confirmed:r['errors'].append('access_confirmation_required');return r
 c=Client()
 try:
  html=c.get(BASE).decode('utf-8','replace'); cards=sections(html,'Currently We Are Looking For');r['pages'].append({'url':BASE,'cards':len(cards)});r['unprocessed']=len(cards)
  for card in cards[:40]:
   title=card['title']; text=' '.join(card['parts']); links=[urljoin(BASE,x) for x in card['links']]; pdfs=[u for u in links if allowed(u) and urlsplit(u).netloc=='mcml.ai' and re.fullmatch(r'/uploads/[^/]+\.pdf',urlsplit(u).path,re.I)]; url=pdfs[0] if pdfs else BASE
   if pdfs and not re.search(PRO,title,re.I):text+=' '+pdf_text(c.get(url,8_000_000))
   employer='TUM' if re.search(r'\bTUM\b',title) else 'LMU' if re.search(r'\bLMU\b',title) else None
   row=record(title,text,url,links,employer=employer);row['filename_date_hint']=re.search(r'/uploads/(\d{4}-\d{2}-\d{2})-',url)[1] if re.search(r'/uploads/(\d{4}-\d{2}-\d{2})-',url) else None
   
   if production:row['description']=text
   row['duplicate_review']=duplicate(row,existing) if r['existing_csv_comparison']['status']=='loaded' else 'not_checked';r['samples'].append(row);r['unprocessed']-=1
 except (ValueError,requests.RequestException,RuntimeError) as e:r['errors'].append({'stage':'central','error':str(e) if isinstance(e,ValueError) else type(e).__name__})
 if groups and not r['errors']:
  try:
   for u in (GROUP,PROJECTS):
    soup=BeautifulSoup(c.get(u).decode('utf-8','replace'),'html.parser'); main=soup.find('main') or soup.find('article') or soup; text=clean(main.get_text(' ',strip=True));r['pages'].append({'url':u,'description_length':len(text)})
    structure={};topics,restrictions=group_topics(str(main),u,structure);r['pages'][-1]['structure']=structure
    r['group_enrollment_policies'].append({'url':u,'employer':'TUM','restrictions':restrictions,'scope':'group_page_only'})
    # No whole-page fallback: aggregate text is not an individual project.
    for row in topics:
     row['group_enrollment_restrictions']=restrictions;row['duplicate_review']=duplicate(row,existing) if r['existing_csv_comparison']['status']=='loaded' else 'not_checked'
    r['research_enquiries'].extend(topics)
   for row in r['samples']:
    if row['employer']=='TUM' and 'computer vision group' in row['title'].casefold():
     row['related_group_policies']=[x for x in r['group_enrollment_policies'] if x['restrictions']]
  except (ValueError,requests.RequestException) as e:r['errors'].append({'stage':'group','error':str(e) if isinstance(e,ValueError) else type(e).__name__})
 for row in r['samples']:row['enrollment_compatibility']=enrollment_review(row)
 r['robots_checked_hosts']=sorted(c.rules);c.s.close();return r

class Tests(unittest.TestCase):
 def test_section(self):self.assertEqual(len(sections('<h2>Currently We Are Looking For</h2><h3>Student assistant</h3><p>Python <a href="/uploads/a.pdf">Learn more</a></p><h2>Other</h2><h3>PhD</h3>','Currently We Are Looking For')),1)
 def test_missing(self):
  with self.assertRaises(ValueError):sections('<h2>Other</h2>','Currently We Are Looking For')
 def test_student(self):self.assertTrue(record('Student assistant','Python',BASE)['eligible'])
 def test_master(self):self.assertEqual(record('Master thesis','XAI',BASE)['category'],'direct_thesis')
 def test_phd(self):self.assertFalse(record('PhD position','Master thesis',BASE)['eligible'])
 def test_bachelor(self):self.assertFalse(record('Bachelor thesis','Python',BASE)['eligible'])
 def test_history(self):self.assertFalse(record('Master thesis','MTU Aero Engines',BASE,provenance='historical')['eligible'])
 def test_enquiry(self):self.assertFalse(record('Master thesis','Python',BASE,provenance='research_enquiry')['eligible'])
 def test_restriction(self):self.assertFalse(record('Student assistant','TUM students only',BASE)['eligible'])
 def test_deadline(self):self.assertFalse(record('Master thesis','Apply by November 30, 2026',BASE,today=dt.date(2027,1,1))['eligible'])
 def test_paid(self):self.assertEqual(record('Student assistant','TUM-standard compensation',BASE)['payment_status'],'paid_explicit')
 def test_industry(self):self.assertTrue(record('Master thesis','Partner MTU Aero Engines',BASE)['industry_evidence'])
 def test_skill(self):self.assertEqual(record('Student assistant','Python',BASE)['technical_relevance'],'skill_only_review')
 def test_gate(self):self.assertEqual(diagnostic()['errors'],['access_confirmation_required'])
 def test_host(self):self.assertFalse(allowed('https://mcml.ai@evil.com/'))
 def test_homepage(self):self.assertFalse(record('Master thesis','XAI',BASE,['https://example.com/'])['external_application_urls'])
 def test_id(self):self.assertEqual(external_id('https://jobs.is.mpg.de/en/jobposting/'+'a'*41+'/apply'),'jobs.is.mpg.de:'+'a'*41)
 def test_duplicate(self):self.assertEqual(duplicate(record('Master thesis','XAI',BASE),[{'url':BASE,'title':'Master thesis'}]),'exact_url_title')
 def test_distinct(self):self.assertEqual(duplicate(record('Master thesis A','XAI',BASE),[{'url':BASE,'title':'Master thesis B'}]),'no_match_found')
 def test_pdf(self):
  with pymupdf.open() as d:
   p=d.new_page();p.insert_text((50,50),'Master thesis in computer vision. Python and deep learning. '*2); data=d.tobytes()
  self.assertIn('Master thesis',pdf_text(data))
 def test_robots(self):
  c=Client();rp=RobotFileParser();rp.parse(['User-agent: *','Disallow: /']);c.rules['mcml.ai']=rp
  with self.assertRaisesRegex(ValueError,'robots_denied'):c.get(BASE)
  c.s.close()
 def test_lmu_live(self):
  k='306097860038eea7927938a96509b319c75cce68'
  self.assertEqual(external_id('https://job-portal.lmu.de/jobposting/'+k),'job-portal.lmu.de:'+k)
  self.assertIsNone(external_id('https://job-portal.lmu.de.evil.org/jobposting/'+k))
 def test_location(self):
  self.assertEqual(record('Student assistant','Location: Garching',BASE)['location'],'Garching')
  self.assertIsNone(record('LMU Munich student assistant','Python',BASE)['location'])
 def test_identity(self):
  a=record('Master thesis A','XAI',BASE);b=record('Master thesis B','XAI',BASE)
  self.assertNotEqual(a['vacancy_identity'],b['vacancy_identity'])
  self.assertEqual(duplicate(a,[b]),'no_match_found')
 def test_group_table(self):
  rows,policy=group_topics('<main><p>TUM students only</p><table><tr><td>Vision reconstruction</td><td>Master thesis, PyTorch</td></tr><tr><td>Other</td><td>Bachelor thesis</td></tr></table></main>',PROJECTS)
  self.assertEqual(len(rows),1);self.assertFalse(rows[0]['eligible']);self.assertEqual(policy,['TUM students only'])
 def test_group_heading(self):
  rows,_=group_topics('<main><h3>Uncertainty estimation</h3><p>Master thesis in deep learning</p><h3>Other</h3><p>Bachelor thesis</p></main>',PROJECTS)
  self.assertEqual([x['title'] for x in rows],['Uncertainty estimation'])
 def test_group_policy_separate(self):
  rows,policy=group_topics('<main><p>Only available for students of TU München</p></main>',GROUP)
  self.assertTrue(policy);self.assertFalse(rows)
  self.assertTrue(record('Student assistant','Python',BASE)['eligible'])
 def test_matrix(self):
  html='<table><tr><th>Project</th><th>Advisor</th><th colspan="4">Suitable as</th><th>Prerequisites</th></tr><tr><th>IDP</th><th>GR</th><th>BT</th><th>MT</th></tr><tr><td>General Topics in AI</td><td colspan="6">Contact us</td></tr><tr><td>Reconstruction</td><td><a href="/members/advisor">Advisor</a></td><td>❌</td><td>❌</td><td>❌</td><td>✅</td><td>Deep learning</td></tr><tr><td>Other</td><td>A</td><td>✅</td><td>✅</td><td>✅</td><td>❌</td><td>Python</td></tr></table>'
  stats={};rows,_=group_topics(html,PROJECTS,stats)
  self.assertEqual([x['title'] for x in rows],['Reconstruction']);self.assertEqual(stats['master_no'],1);self.assertEqual(stats['general_rows'],1);self.assertEqual(rows[0]['project_reference_urls'],['https://cvg.cit.tum.de/members/advisor']);self.assertFalse(rows[0]['eligible'])
 def test_empty(self):
  d={};rows,_=group_topics('<h2>Master/Bachelor Theses</h2><h2>Other</h2>',GROUP,d);self.assertFalse(rows);self.assertEqual(d['empty_rejected'],1)
 def test_general_no_inflation(self):
  rows,_=group_topics('<h2>Master/Bachelor Theses</h2><p>Deep learning and Python</p>',GROUP);self.assertEqual(rows[0]['technical_relevance'],'not_assessed')
 def test_enrollment_review(self):
  row=record('Student assistant','Python',BASE);row['related_group_policies']=[{'restrictions':['TUM students only']}];self.assertEqual(enrollment_review(row),'group_restriction_review');self.assertTrue(row['eligible'])
 def test_matrix_unknown(self):
  d={};rows,_=group_topics('<table><tr><th>IDP GR BT MT</th></tr><tr><td>Topic</td><td>A</td><td>yes</td><td>yes</td><td>yes</td><td>?</td><td>Python</td></tr></table>',PROJECTS,d);self.assertFalse(rows);self.assertEqual(d['master_unknown'],1)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--self-test',action='store_true');p.add_argument('--diagnostic',action='store_true');p.add_argument('--access-confirmed',action='store_true');p.add_argument('--groups',action='store_true',help='Also confirm access for cvg.cit.tum.de before using');p.add_argument('--existing-csv');a=p.parse_args()
 if a.self_test:unittest.main(argv=['mcml.py'])
 elif a.diagnostic:
  rows,meta=load_existing(a.existing_csv);r=diagnostic(a.access_confirmed,a.groups,rows,meta);Path('mcml_diagnostic.json').write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8');print('MCML',VERSION,'records',len(r['samples']),'errors',len(r['errors']),'report: mcml_diagnostic.json')
 else:p.print_help()
