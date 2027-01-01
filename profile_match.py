import re
from functools import lru_cache

# Research preferences, not claims of proficiency.
GROUPS = {
 'explainable ai': ('xai','explainable artificial intelligence','interpretable machine learning','interpretable deep learning','model interpretability','mechanistic interpretability','model attribution','b-cos','feature attribution','erklärbare ki','explainability','interpretability','interpretable models','saliency maps','concept-based explanations'),
 'trustworthy ai': ('responsible ai','ai safety','model robustness','adversarial robustness','trustworthy artificial intelligence','ai alignment','domain shift','corruption robustness','backdoor detection'),
 'computer vision': ('image classification','image segmentation','object detection','bildverarbeitung','computer vision'),
 'large language model': ('llm','llms','large language models','sprachmodelle'),
 'natural language processing': ('nlp',),
 'audio codec': ('audio codecs','audio coding'),
 'signal processing': ('signalverarbeitung','signalverarbeitung und -übertragung'),
 'generative ai': ('generative artificial intelligence','foundation models','diffusion models','generative ki'),
 'symbolic ai': ('constraint solving','automated planning','knowledge representation'),
 'artificial intelligence': ('künstliche intelligenz','ki','ai'),
 'machine learning': ('maschinelles lernen',),
 'software development': ('softwareentwicklung','ki & softwareentwicklung'),
}
CORE = {'explainable ai','trustworthy ai','computer vision'}
@lru_cache(maxsize=512)
def pattern(term):
    return re.compile(r'(?<!\w)'+re.escape(term.strip())+r'(?:s|es)?(?!\w)',re.I)

def matches(term,text):
    return bool(pattern(term).search(text))

def interests(text, terms):
    aliases = {a:k for k, values in GROUPS.items() for a in values}
    result=[]
    for term in dict.fromkeys([aliases.get(t,t) for t in terms]+list(GROUPS)):
        if any(matches(a,text) for a in (term,*GROUPS.get(term,()))):
            result.append(term)
    return result
