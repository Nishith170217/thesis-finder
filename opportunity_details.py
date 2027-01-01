import re
from bs4 import BeautifulSoup

def details(job):
    text=' '.join(BeautifulSoup(job.get('description') or '', 'html.parser').get_text(' ',strip=True).split())
    def evidence(pattern):
        m=re.search(pattern,text,re.I)
        if not m: return ''
        left=max(text.rfind('. ',0,m.start()),text.rfind('; ',0,m.start()))+1
        ends=[i for i in (text.find('. ',m.end()),text.find('; ',m.end())) if i>=0]
        right=min(ends)+1 if ends else len(text)
        return text[max(left,m.start()-100):min(right,m.end()+150)].strip()
    months=r'(?:January|February|March|April|May|June|July|August|September|October|November|December|Januar|Februar|März|Mai|Juni|Juli|Oktober|Dezember)'
    duration=re.search(r'\b\d{1,2}(?:\s*[-–]\s*\d{1,2})?\s*(?:months?|monate[n]?|weeks?|wochen)\b',text,re.I)
    return {'start_date_evidence':evidence(r'\b(?:ab sofort|zum nächstmöglichen zeitpunkt|as soon as possible|available immediately|(?:start(?:ing)?(?: date)?|beginn|starttermin|ab)\s*(?:[:–-]|in|from|on)?\s*(?:'+months+r'\s+20\d{2}|early\s+20\d{2}|\d{1,2}[./]\d{1,2}[./]\d{2,4}))\b'), 'duration_evidence':duration.group(0) if duration else '', 'payment_evidence':'; '.join(job.get('payment_evidence', [])) if job.get('source','').lower() == 'fortiss' else evidence(r'\b(?:paid thesis|monthly stipend|unpaid thesis|vergütung|monatliches stipendium|remuneration|compensation)\b'), 'language_evidence':evidence(r'\b(?:german|english|deutsch|englisch|deutschkenntnisse|englischkenntnisse)\b')}
