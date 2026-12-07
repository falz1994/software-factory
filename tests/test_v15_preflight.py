"""Controles de la evidencia antes de consumir jueces, sin API real."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch
import test_v14_reliability as base
f=base.f

class V15(unittest.TestCase):
 setUp=base.V14.setUp
 git=base.V14.git
 write_contract=base.V14.write_contract
 seal=base.V14.seal
 evaluate=base.V14.evaluate
 judge=base.V14.judge
 report=base.V14.report
 def test_long_output_has_explicit_excerpts_and_intact_archive(self):
  token=f.AUDIT_DIR.set(self.work)
  try:r=f.run_tests(self.repo,{'tests':[['python3','-c','print("x"*40000)']]*4})
  finally:f.AUDIT_DIR.reset(token)
  compact=f.judge_test_evidence(r)
  self.assertLess(len(json.dumps(compact)),22000)
  self.assertTrue(compact[0]['stdout_excerpt'])
  for row in compact:
   ref=row['stdout_archive'];data=(self.work/ref['path']).read_bytes()
   self.assertEqual(f.digest(data),ref['sha256']);self.assertEqual(len(data),40001)
 def test_large_unarchived_output_is_not_silently_discarded(self):
  with self.assertRaisesRegex(f.FactoryError,'sin log completo'):f.judge_test_evidence([{'stdout':'x'*25000}])
 def test_preflight_detects_generated_file_mutation_without_judges(self):
  self.c['tasks'][0]['tests']=[['python3','-c','from pathlib import Path; Path("a").write_text("generated")']]
  self.write_contract();self.seal()
  with patch.object(f,'request_judge') as judge,self.assertRaisesRegex(f.FactoryError,'modificaron archivos'):f.preflight_cmd(self.repo)
  judge.assert_not_called();self.assertFalse((self.work/'report.json').exists())
 def test_preflight_success_never_approves_or_overwrites_report(self):
  self.seal();(self.work/'report.json').write_text('{"status":"failed"}')
  with contextlib.redirect_stdout(io.StringIO()),patch.object(f,'request_judge') as judge:self.assertEqual(f.preflight_cmd(self.repo),0)
  judge.assert_not_called();self.assertEqual(self.report()['status'],'failed')
 def ui(self,script):
  task=self.c['tasks'][0];task.update(ui=True,screenshots=['.software-factory/shot.png'],capture=[['python3','-c',script]],visual_criteria=['C-1'])
  self.write_contract();self.seal()
 def test_capture_size_fails_before_any_judge(self):
  self.ui('from pathlib import Path; Path(".software-factory/shot.png").write_bytes(b"x"*2000001)')
  with patch.object(f,'call_judge') as judge:
   self.assertEqual(self.evaluate(),1)
   judge.assert_not_called()
  self.assertEqual(self.report()['failure_stage'],'preflight')
 def test_preflight_missing_capture_fails_without_api(self):
  self.ui('pass')
  with patch.object(f,'request_judge') as judge,self.assertRaisesRegex(f.FactoryError,'Captura ausente'):f.preflight_cmd(self.repo)
  judge.assert_not_called()
 def test_quota_diagnostic_does_not_claim_product_rejection(self):
  response=base.SimpleNamespace(status_code=429,headers={'Retry-After':'60'},json=lambda:{'error':{'message':'private upstream body'}})
  report={'judge_token_budget':{'limit':0,'used':0}}
  token=f.ACTIVE_REPORT.set(report)
  try:
   with patch.object(f,'api_key',return_value='secret'),patch('requests.post',return_value=response),self.assertRaisesRegex(f.JudgeError,'cuota o límite'):f.request_judge({'model':f.MODEL,'max_tokens':100},'visual')
  finally:f.ACTIVE_REPORT.reset(token)
  attempt=report['judge_attempts'][0]
  self.assertEqual(attempt['retry_after_seconds'],60);self.assertTrue(attempt['rate_limited'])
  self.assertNotIn('private',json.dumps(attempt));self.assertNotIn('secret',json.dumps(attempt))
