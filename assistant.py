"""One search cycle. Schedule externally; no credentials stored in code."""
import argparse
import threading
import tracking
from research_sources import vacancy_ids, reset_enquiries, export_enquiries
import time
from zoneinfo import ZoneInfo
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from employer_sources import configured_sources
from portal_sources import sources
from local_config import load
from opportunity_details import details
from freshness import assess, digest_only
import logging
import os
import re
import sqlite3
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
import requests
from main import fetch_jobs, fetch_stellenwerk_jobs, fetch_fraunhofer_jobs, evaluate_opportunity, analyse_relevance, export_results, get_opportunity_rank

LOG = logging.getLogger(__name__)
def canonical(url):
    p = urlsplit(url)
    q = [(k,v) for k,v in parse_qsl(p.query) if not k.lower().startswith('utm_') and k.lower() not in {'gclid','fbclid'}]
    return urlunsplit((p.scheme.lower(),p.netloc.lower(),p.path.rstrip('/'),urlencode(sorted(q)),''))

def norm(s):
    return ' '.join(re.findall(r'\w+',str(s or '').casefold()))

def fingerprint(job):
    parts = [norm(job.get(k)) for k in ('company_name','title','location')]
    return '|'.join(parts) if all(parts) else canonical(job['url'])

def deduplicate(jobs, rejected=None):
    seen_urls=set(); seen_keys=set(); seen_ids=set(); result=[]
    for job in sorted(jobs,key=lambda j: j.get('source')=='Arbeitnow'):
        if not job.get('url'):
            if rejected is not None: rejected(job,"missing_url")
            continue
        url=canonical(job['url']); key=fingerprint(job)
        ids=vacancy_ids(job)
        if url in seen_urls or key in seen_keys or ids & seen_ids:
            if rejected is not None: rejected(job,"duplicate_url" if url in seen_urls else "duplicate_identity" if ids & seen_ids else "duplicate_fingerprint")
            continue
        seen_ids.update(ids)
        seen_urls.add(url); seen_keys.add(key); result.append(job)
    return result

def send(message, markup=None):
    token=os.environ.get('TELEGRAM_BOT_TOKEN'); chat=os.environ.get('TELEGRAM_CHAT_ID')
    if not token or not chat: return False
    try:
        r=requests.post(f'https://api.telegram.org/bot{token}/sendMessage',json={'chat_id':chat,'text':message[:4000],'disable_web_page_preview':True, **({'reply_markup':markup} if markup else {})},timeout=30)
        return r.ok and r.json().get('ok') is True
    except (requests.RequestException,ValueError):
        LOG.warning('Telegram delivery failed; will retry next run')
        return False

def connect_state():
    db=sqlite3.connect('assistant_state.db')
    db.execute('CREATE TABLE IF NOT EXISTS sightings (key TEXT PRIMARY KEY, url TEXT, source TEXT, title TEXT, score INTEGER, first_seen TEXT DEFAULT CURRENT_TIMESTAMP, last_seen TEXT DEFAULT CURRENT_TIMESTAMP, notified INTEGER DEFAULT 0)')
    if 'status' not in {r[1] for r in db.execute('PRAGMA table_info(sightings)')}:
        db.execute("ALTER TABLE sightings ADD COLUMN status TEXT DEFAULT 'new'")
    tracking.migrate(db)
    db.commit()
    return db

def reason(e):
    topics=set(e['matching_interests']); notes=[]
    if 'explainable ai' in topics: notes.append('Connects to interpretable image classification and B-cos research')
    if 'trustworthy ai' in topics: notes.append('Connects to robustness and cross-dataset experiments')
    if 'computer vision' in topics: notes.append('Connects to classification, segmentation and object detection experience')
    return '; '.join(notes) or 'Research topics: '+', '.join(e['matching_interests'])

def run(notify=False):
    reset_enquiries()
    audit=[]
    def record(job, reason, evaluation=None):
        if job.get("source") not in ("Cyber Valley","MCML"): return
        audit.append(dict(source=job["source"],title=job.get("title"),reason=reason,score=(evaluation or {}).get("score"),matching_interests=(evaluation or {}).get("matching_interests",[])))
    jobs=[]
    LOG.info("Experimental sources enabled: %s", ", ".join(n for n,_ in sources()) or "none")
    for name,fetch in [('Arbeitnow',fetch_jobs),('Stellenwerk',fetch_stellenwerk_jobs),('Fraunhofer',fetch_fraunhofer_jobs)]+configured_sources()+sources():
        try:
            batch=fetch()
            for j in batch: j['source']=name
            jobs.extend(batch); LOG.info('%s: %s listings',name,len(batch))
        except Exception as exc:
            LOG.error('%s failed: %s',name,type(exc).__name__)
    export_enquiries()
    if not jobs: raise RuntimeError('No listings collected; previous report preserved')
    results=[]
    for job in jobs:
        job["freshness"] = assess(job)
        if job.get("source") in ("Cyber Valley","MCML") and job["freshness"]["availability_status"] not in ("Closed","Deadline passed"):
            job["freshness"]["availability_status"]="Unconfirmed"
    for job in jobs:
        if job["freshness"]["availability_status"] in ("Closed", "Deadline passed"): record(job,"closed_or_expired")
    for job in deduplicate([j for j in jobs if j["freshness"]["availability_status"] not in ("Closed", "Deadline passed")], record):
        evaluation=evaluate_opportunity(job)
        if evaluation['relevant']: results.append((job,evaluation))
        record(job, 'selected' if evaluation['relevant'] else 'location_unknown' if not job.get('location') else 'outside_germany' if evaluation['category']=='Outside Germany' else 'not_relevant', evaluation)
    results.sort(key=lambda x:(get_opportunity_rank(x[1]['category']),-x[1]['score']))
    export_results(results)
    path=Path('thesis_opportunities.csv')
    with path.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f); rows=list(reader); fields=reader.fieldnames
    by_url={j['url']:(j,e) for j,e in results}
    extra=['source','start_date_evidence','duration_evidence','payment_evidence','language_evidence','personal_match_reason']+list(assess({}))+["degree_status","degree_check_required","advertised_start_status","start_metadata","payment_status","institute","application_deadline","industry_evidence","portal_added_date","enrollment_compatibility","vacancy_identity"]
    for row in rows:
        j,e=by_url[row['url']]; row.update(details(j)); row.update(j['freshness']); row['source']=j['source']
        for key in ('degree_status','degree_check_required','advertised_start_status','start_metadata','payment_status'):
            row[key]=j.get(key,'')
        if j.get('source')=='FZI':
            row['start_date_evidence']=j.get('start_evidence','')
            row['payment_evidence']='; '.join(j.get('payment_evidence',[]))
        if j.get('source')=='OFFIS':
            row['start_date_evidence']='; '.join(j.get('start_evidence',[]))
            row['payment_evidence']='; '.join(j.get('payment_evidence',[]))
            if row['availability_status'] not in ('Closed','Deadline passed'):
                row['availability_status']='Unconfirmed'
        for key in ('institute','application_deadline'):
            row[key]=j.get(key) or ''
        row['industry_evidence']='; '.join(j.get('industry_evidence',[]) or [])
        if j.get('source')=='Helmholtz Munich':
            row['start_date_evidence']='; '.join(j.get('start_evidence',[]))
            row['payment_evidence']='; '.join(j.get('payment_evidence',[]))
        for key in ('portal_added_date','enrollment_compatibility','vacancy_identity'):
            row[key]=j.get(key) or ''
        if j.get('source') in ('Cyber Valley','MCML'):
            row['payment_evidence']='; '.join(j.get('payment_evidence',[]))
        row['personal_match_reason']=reason(e)+'; verify eligibility and graduation timing.'
    tmp=path.with_suffix('.tmp')
    with tmp.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields+extra); writer.writeheader(); writer.writerows(rows)
    tmp.replace(path)
    for item in audit:
        if item["reason"] == "selected": item["reason"] = "exported"
    audit_path=Path("vacancy_filter_diagnostic.json")
    audit_tmp=audit_path.with_suffix(".tmp")
    audit_tmp.write_text(json.dumps({"version":"17.8.4","candidates":audit},ensure_ascii=False,indent=2),encoding="utf-8")
    audit_tmp.replace(audit_path)
    with connect_state() as db:
        db.execute('CREATE TABLE IF NOT EXISTS sightings (key TEXT PRIMARY KEY, url TEXT, source TEXT, title TEXT, score INTEGER, first_seen TEXT DEFAULT CURRENT_TIMESTAMP, last_seen TEXT DEFAULT CURRENT_TIMESTAMP, notified INTEGER DEFAULT 0)')
        db.execute('CREATE TABLE IF NOT EXISTS digests (day TEXT PRIMARY KEY)')
        digest=[]
        for job,e in results:
            key=fingerprint(job); url=canonical(job['url'])
            prior=db.execute('SELECT key FROM sightings WHERE url=? OR key=?',(url,key)).fetchone()
            if prior: key=prior[0]
            db.execute('INSERT INTO sightings(key,url,source,title,score) VALUES(?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET url=excluded.url,source=excluded.source,title=excluded.title,score=excluded.score,last_seen=CURRENT_TIMESTAMP',(key,url,job['source'],job['title'],e['score']))
            db.commit()
            a=analyse_relevance(job,e)
            notified,status=db.execute('SELECT notified,status FROM sightings WHERE key=?',(key,)).fetchone()
            if status != 'new': continue
            high=e['category']=="Relevant Master's Thesis" and a['application_priority']=='High' and bool(set(e['matching_interests']) & {'explainable ai','trustworthy ai','computer vision','deep learning','machine learning','large language model','neural network'})
            high = high and not digest_only(job["freshness"])
            if not notified and not high: digest.append((key,job,e))
            if notify and not notified and high:
                msg=f"Score: {e['score']}\nThesis match: {job['title']}\n{job.get('company_name','')} | {job.get('location','')}\n{reason(e)}\n{a['language_note']}\nVerify availability, start date, duration and compensation.\n{job['url']}"
                if send(msg, tracking.buttons(key)): db.execute('UPDATE sightings SET notified=1 WHERE key=?',(key,)); db.commit()
        day=datetime.now(ZoneInfo("Europe/Berlin")).date().isoformat()
        if notify and digest and not db.execute('SELECT 1 FROM digests WHERE day=?',(day,)).fetchone():
            batch=sorted(digest,key=lambda item: digest_only(item[1]["freshness"]))[:8]
            message='Daily thesis assistant digest (new alternatives)\n'+ '\n\n'.join(f"{j['title']} | {j.get('location','')}\n{j['freshness']['freshness_status']} | {j['freshness']['availability_status']} — verify availability\n{j['url']}" for _,j,e in batch)
            if len(message)<=4000 and send(message):
                db.executemany('UPDATE sightings SET notified=1 WHERE key=?',[(k,) for k,_,_ in batch]); db.execute('INSERT INTO digests VALUES(?)',(day,))
    LOG.info('%s relevant unique listings',len(results))

if __name__=='__main__':
    load()
    parser=argparse.ArgumentParser()
    parser.add_argument('--notify',action='store_true')
    parser.add_argument('--loop',action='store_true',help='Repeat every six hours after completion')
    parser.add_argument('--test-notification',action='store_true')
    parser.add_argument('--list',action='store_true')
    parser.add_argument('--status',nargs=2,metavar=('KEY','STATUS'))
    args=parser.parse_args()
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    if args.test_notification:
        raise SystemExit(0 if send('Thesis assistant: notification test') else 'Telegram delivery failed; check environment variables privately.')
    if args.list or args.status:
        with connect_state() as db:
            if args.status:
                key,status=args.status
                if status not in tracking.STATUSES: parser.error('Invalid status')
                if not tracking.set_status(db,key,status): parser.error('Unknown key')
            else:
                for row in db.execute('SELECT key,status,title FROM sightings ORDER BY score DESC'): print(*row,sep=' | ')
        raise SystemExit(0)
    if args.notify and not all(os.getenv(k) for k in ('TELEGRAM_BOT_TOKEN','TELEGRAM_CHAT_ID')): parser.error('Set Telegram environment variables privately before enabling notifications')
    stop=threading.Event()
    if args.notify and args.loop:
        threading.Thread(target=tracking.poll,args=(connect_state,stop),daemon=True).start()
    while True:
        try: run(args.notify)
        except Exception:
            if not args.loop: raise
            LOG.exception('Search cycle failed; retrying next cycle')
        if not args.loop: break
        time.sleep(21600)
