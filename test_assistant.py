import unittest
from main import evaluate_opportunity
from assistant import deduplicate
from profile_match import interests
class Tests(unittest.TestCase):
    def test_substring(self):
        self.assertNotIn('large language model',interests('allmählich vollmotiviert', ['llm']))
    def test_synonyms(self):
        self.assertEqual(interests('LLMs and large language models',['llm','large language model']),['large language model'])
    def test_relevance(self):
        j={'title':"Master's Thesis: Mechanistic Interpretability",'description':'Neural networks','location':'Germany'}
        self.assertTrue(evaluate_opportunity(j)['relevant'])
        j.update(title="Master's Thesis: Electrolysis",description='vollmotiviert',tags=['LLM'])
        self.assertFalse(evaluate_opportunity(j)['relevant'])
    def test_dedup(self):
        j={'title':'Thesis AI','company_name':'Employer','location':'Berlin','url':'https://example.com/job?utm_source=x','source':'Arbeitnow'}
        k=dict(j,url='https://employer.example/job',source='Employer')
        self.assertEqual(deduplicate([j,k]),[k])
if __name__=='__main__': unittest.main()
