import unittest, tempfile, os, json, csv
from pathlib import Path
from unittest.mock import patch
import assistant, research_sources as r
from main import evaluate_opportunity

def candidate(title='AI Research Engineering', text='Working student computer vision deep learning Python', **kw):
    return r.normalize(dict(dict(source='Cyber Valley',title=title,description=text,eligible=True,category='student_alternative',location='Tübingen',technical_relevance='topic_match',url='https://cyber-valley.de/job/test',payment_status='unknown'),**kw))
class Correction(unittest.TestCase):
    def test_student_metadata(self):
        self.assertEqual(evaluate_opportunity(candidate())['category'],'Relevant Student Job / Internship')
    def test_geospatial(self):
        self.assertTrue(evaluate_opportunity(candidate('Geospatial AI Research','Working student AI agents Python'))['relevant'])
    def test_skill_only(self):
        self.assertFalse(evaluate_opportunity(candidate('Remote Sensing Research','Working student Python',technical_relevance='skill_only_review'))['relevant'])
    def test_founders(self):
        self.assertFalse(evaluate_opportunity(candidate('Founders Office','Working student business operations',technical_relevance='no_match'))['relevant'])
    def test_unknown_location(self):
        self.assertFalse(evaluate_opportunity(candidate(source='MCML',location=None))['relevant'])
    def test_no_scope_leak(self):
        self.assertFalse(evaluate_opportunity(candidate(source='Other'))['relevant'])
    def test_duplicate_reason(self):
        a=candidate(); reasons=[]; self.assertEqual(len(assistant.deduplicate([a,a],lambda j,x:reasons.append(x))),1);self.assertEqual(reasons,['duplicate_url'])
    def test_export_audit(self):
        old=os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            try:
                os.chdir(d)
                with patch.object(assistant,'fetch_jobs',return_value=[]),patch.object(assistant,'fetch_stellenwerk_jobs',return_value=[]),patch.object(assistant,'fetch_fraunhofer_jobs',return_value=[]),patch.object(assistant,'configured_sources',return_value=[]),patch.object(assistant,'sources',return_value=[('Cyber Valley',lambda:[candidate()]),('MCML',lambda:[candidate(source='MCML',location=None,url='https://mcml.ai/test')])]):assistant.run(False)
                self.assertEqual([x['reason'] for x in json.loads(Path('vacancy_filter_diagnostic.json').read_text())['candidates']],['exported','location_unknown'])
                self.assertEqual(len(list(csv.DictReader(Path('thesis_opportunities.csv').read_text(encoding='utf-8-sig').splitlines()))),1)
            finally:os.chdir(old)
