"""Conservación antes/después sin datos de un proyecto particular."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch
import test_v14_reliability as base
f=base.f

class V19(unittest.TestCase):
 setUp=base.V14.setUp
 git=base.V14.git
 write_contract=base.V14.write_contract
 seal=base.V14.seal
 evaluate=base.V14.evaluate
 judge=base.V14.judge
 report=base.V14.report
 def plan(self,argv=None):
  self.c.update(planning_version=19,delivery_id='preservar-funcion',baseline_setup_paths=[])
  self.c['tasks'][0].update(review_profile='focused',preservation=[{'behavior':'a sigue conteniendo base','argv':argv or ['grep','base','a']}])
  self.c['tasks'][0]['criteria'][0]['evidence_tests']=[0];self.write_contract();self.seal()
 def baseline(self):
  with contextlib.redirect_stdout(io.StringIO()):return f.baseline_cmd(self.repo)
 def test_missing_baseline_blocks_before_tests_and_judges(self):
  self.plan()
  with patch.object(f,'run_tests') as runner:self.assertEqual(self.evaluate(),1);runner.assert_not_called()
  self.assertIn('línea base',self.report()['errors'][0])
 def test_before_and_after_are_executed_without_duplicate_commands(self):
  self.plan();self.assertEqual(self.baseline(),0)
  (self.repo/'a').write_text('base mejorada');self.git('add','a');self.git('commit','-qm','mejora')
  with patch.object(f,'run_tests',wraps=f.run_tests) as runner:self.assertEqual(self.evaluate(),0)
  self.assertEqual(len(runner.call_args.args[1]['tests']),1)
  self.assertEqual(self.report()['baseline']['status'],'passed');self.assertEqual(f.verify(self.repo,True),[])
 def test_regression_after_green_baseline_blocks_approval(self):
  self.plan();self.baseline();(self.repo/'a').write_text('roto')
  self.assertEqual(self.evaluate(),1);self.assertNotEqual(self.report()['status'],'passed')
 def test_preexisting_failure_is_archived_and_not_approved(self):
  self.plan(['grep','missing','a']);self.assertEqual(self.baseline(),1)
  before=json.loads((self.work/'baseline.json').read_text());self.assertEqual(before['status'],'failed')
  self.assertTrue((self.work/'baselines'/before['run_id']/'baseline.json').exists())
  self.assertEqual(self.evaluate(),1)
 def test_cannot_manufacture_before_after_implementation(self):
  self.plan();(self.repo/'a').write_text('base cambiado')
  with self.assertRaisesRegex(f.FactoryError,'Ya hay cambios'):self.baseline()
 def test_new_test_setup_is_allowed_and_must_remain_intact(self):
  self.c.update(planning_version=19,delivery_id='test-first',baseline_setup_paths=['tests/check.py'])
  t=self.c['tasks'][0];t.update(review_profile='focused',preservation=[{'behavior':'función conserva base','argv':['python3','tests/check.py']}]);t['criteria'][0]['evidence_tests']=[0]
  self.write_contract();self.seal();(self.repo/'tests').mkdir();p=self.repo/'tests/check.py';p.write_text('from pathlib import Path\nassert "base" in Path("a").read_text()\n')
  self.assertEqual(self.baseline(),0);p.write_text('pass\n')
  self.assertEqual(self.evaluate(),1);self.assertIn('preparación',self.report()['errors'][0])
 def test_non_test_setup_paths_are_rejected(self):
  self.plan();self.c['baseline_setup_paths']=['backend/main.py'];self.write_contract()
  with self.assertRaisesRegex(f.FactoryError,'pruebas/fixtures'):f.load_contract(self.repo)
 def test_baseline_logs_cannot_be_changed(self):
  self.plan();self.baseline();r=json.loads((self.work/'baseline.json').read_text());ref=r['tests'][0]['stdout_archive']
  (self.work/'baselines'/r['run_id']/ref['path']).write_text('fake')
  self.assertEqual(self.evaluate(),1);self.assertIn('alterado',self.report()['errors'][0])
 def test_resume_keeps_original_baseline_in_new_unit(self):
  self.plan();self.baseline();(self.repo/'a').write_text('base mejorada');self.git('add','a');self.git('commit','-qm','mejora')
  self.git('branch','feature-resume');f.end_work(self.repo);old=self.id;token=f.WORK_ID.set('s-reanudacion')
  try:
   with contextlib.redirect_stdout(io.StringIO()):f.resume_work_cmd(self.repo,'retomar','feature-resume',old,'continuar autorizado')
   checkout=self.repo/'.software-factory/checkouts/retomar'
   f.seal_scope(checkout,base=self.git('rev-parse','HEAD~1'))
   c,scope=f.evaluation_contract(checkout,True)
   self.assertEqual(f.baseline_evidence(checkout,c,scope)['status'],'passed')
  finally:f.WORK_ID.reset(token)
