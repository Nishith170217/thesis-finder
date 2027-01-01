"""Publication age and explicit availability evidence, independent of match score."""
import re
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

def parse_date(value):
    if not value or isinstance(value, bool): return None
    try:
        s=str(value).strip()
        if re.fullmatch(r'\d{10}(?:\.\d+)?|\d{13}',s):
            n=float(s); return datetime.fromtimestamp(n/1000 if n>=1e12 else n,timezone.utc).date()
        for fmt in ('%d.%m.%Y','%d/%m/%Y','%a %b %d %H:%M:%S UTC %Y'):
            try: return datetime.strptime(s,fmt).date()
            except ValueError: pass
        return datetime.fromisoformat(s.replace('Z','+00:00')).date()
    except (ValueError,TypeError,OverflowError,OSError): return None

def assess(job,today=None):
    today=today or datetime.now(ZoneInfo('Europe/Berlin')).date()
    published=parse_date(job.get('publication_date') or job.get('created_at'))
    age=(today-published).days if published and published<=today else None
    freshness='Unknown' if age is None else 'Fresh' if age<=30 else 'Recent' if age<=90 else 'Aging' if age<=180 else 'Old' if age<=365 else 'Potentially outdated'
    status='Unconfirmed'; evidence=''; deadline=None
    text=job.get('description') or ''
    closed=re.search(r'(?im)^\s*(?:diese (?:abschluss|master)?arbeit (?:ist|wurde) (?:bereits )?vergeben|stelle (?:ist )?besetzt|bereits vergeben|nicht mehr verfügbar|ausschreibung geschlossen|this thesis (?:is no longer available|has been filled)|thesis filled)[.!\s]*$',text)
    if closed: status='Closed'; evidence=closed.group().strip()
    else:
        m=re.search(r'(?im)^\s*(?:bewerbungsfrist|bewerbungsschluss|application deadline|apply by)\s*:?\s*(\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4})\b',text)
        deadline=parse_date(job.get('valid_through') or (m.group(1) if m else None))
        if deadline and deadline<today: status='Deadline passed'; evidence='Application deadline: '+deadline.isoformat()
        else:
            m=re.search(r'(?im)^\s*(?:beginn|start(?: date)?|bearbeitungsbeginn|verfügbar ab)\s*:\s*(ab sofort|sofort|immediately|\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4})\b',text)
            if m:
                start=parse_date(m.group(1)); evidence=m.group().strip()
                if start and start>today: status='Future start stated'
                elif m.group(1).lower() in ('ab sofort','sofort','immediately'): status='Immediate start stated'
    return dict(publication_date=published.isoformat() if published else '',listing_age_days=age if age is not None else '',freshness_status=freshness,availability_status=status,availability_evidence=evidence,availability_check_required=status not in ('Closed','Deadline passed'))

def digest_only(meta):
    return meta['freshness_status'] in ('Unknown','Aging','Old','Potentially outdated')
