import unittest, tempfile, os
from unittest.mock import patch
from pathlib import Path
import research_sources as r, assistant, cybervalley, mcml
class Integration(unittest.TestCase):
 def test_gate(self):
  with patch.dict(os.environ,{'CYBERVALLEY_ACCESS_CONFIRMED':'0','MCML_ACCESS_CONFIRMED':'0'}),patch.object(cybervalley,'diagnostic') as c,patch.object(mcml,'diagnostic') as m:
   self.assertEqual(r.fetch_cybervalley()+r.fetch_mcml(),[]);c.assert_not_called();m.assert_not_called()
 def test_description(self):
  html=cybervalley.Tests().fixture(); self.assertIn('description',cybervalley.parse(html,cybervalley.BASE,production=True));self.assertNotIn('description',cybervalley.parse(html,cybervalley.BASE))
 def test_dedup(self):
  u='https://jobs.is.mpg.de/jobposting/'+'a'*40
  a=dict(url=u,title='A');b=dict(url='https://cyber-valley.de/job/b',title='B',external_application_urls=[u+'/apply']);self.assertEqual(assistant.deduplicate([a,b]),[a])
 def test_enquiry(self):
  self.assertIsNone(r.normalize(dict(eligible=True,category='research_enquiry',description='XAI')))
 def test_unknown_location(self):
  self.assertEqual(r.normalize(dict(eligible=True,category='student_alternative',description='Python',source='MCML'))['location'],'')
 def test_run(self):
  old=os.getcwd()
  with tempfile.TemporaryDirectory() as d:
   try:
    os.chdir(d)
    job=dict(url='https://cyber-valley.de/job/test',title='Master thesis Computer Vision',source='Cyber Valley',company_name='Example',location='Tübingen, Germany',description='Master thesis deep learning computer vision Python PyTorch',tags=[],payment_status='unknown')
    with patch.object(assistant,'fetch_jobs',return_value=[]),patch.object(assistant,'fetch_stellenwerk_jobs',return_value=[]),patch.object(assistant,'fetch_fraunhofer_jobs',return_value=[]),patch.object(assistant,'configured_sources',return_value=[]),patch.object(assistant,'sources',return_value=[('Cyber Valley',lambda:[job])]):assistant.run(False)
    self.assertIn('portal_added_date',Path('thesis_opportunities.csv').read_text());self.assertIn(job['url'],Path('thesis_opportunities.csv').read_text());self.assertTrue(Path('assistant_state.db').exists())
   finally:os.chdir(old)
 def test_export(self):
  old=os.getcwd()
  with tempfile.TemporaryDirectory() as d:
   try:
    os.chdir(d);r._enquiries=[dict(title='Topic A',url='https://example.org'),dict(title='Topic B',url='https://example.org')];r.export_enquiries();self.assertIn('Topic B',Path('research_enquiries.csv').read_text());r.reset_enquiries()
   finally:os.chdir(old)
