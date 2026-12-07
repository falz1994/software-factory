"""Conservación proporcional y omisiones explícitas, sin proveedor real."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch
import test_v14_reliability as base
f=base.f

class V20(unittest.TestCase):
 setUp=base.V14.setUp
 git=base.V14.git
 write_contract=base.V14.write_contract
 seal=base.V14.seal
 evaluate=base.V14.evaluate
 judge=base.V14.judge
 report=base.V14.report
 def plan(self):
  self.c.update(planning_version=20,delivery_id='resultado',preservation_mode='required',baseline_setup_paths=[],baseline_setup_reasons={})
  self.c['tasks'][0].update(review_profile='focused',risk_level='standard',risk_reason='funcionalidad',preservation=[{'behavior':'conservar base','argv':['grep','base','a'],'kind':'assertion','assertion_reason':'grep comprueba directamente el contenido'}])
  self.c['tasks'][0]['criteria'][0]['evidence_tests']=[0]
 def baseline(self):
  with contextlib.redirect_stdout(io.StringIO()):return f.baseline_cmd(self.repo)
 def light(self):
  self.plan();self.c.update(preservation_mode='light',light_paths=['docs/info.rst'],light_reason='corrección textual sin efecto operativo')
  t=self.c['tasks'][0];t.update(preservation=[],risk_level='low',tests=[['test','-f','docs/info.rst']])
  self.write_contract();self.seal();(self.repo/'docs').mkdir();(self.repo/'docs/info.rst').write_text('Información')
 def test_documentation_low_uses_light_with_ordinary_tests(self):
  self.light();self.assertEqual(self.evaluate(),0)
  self.assertEqual(self.report()['baseline']['mode'],'light');self.assertEqual(f.verify(self.repo,True),[])
 def test_light_cannot_hide_code_changes(self):
  self.light();(self.repo/'a').write_text('base alterada')
  with patch.object(f,'run_tests') as tests:self.assertEqual(self.evaluate(),1);tests.assert_not_called()
 def test_high_risk_and_instruction_files_cannot_use_light(self):
  self.light();self.c['tasks'][0]['risk_level']='high';self.c['tasks'][0]['review_profile']='full';self.write_contract()
  with self.assertRaises(f.FactoryError):f.load_contract(self.repo)
  self.c['tasks'][0].update(risk_level='low',review_profile='focused');self.c['light_paths']=['AGENTS.md'];self.write_contract()
  with self.assertRaises(f.FactoryError):f.load_contract(self.repo)
 def suite(self,passed,skipped):
  self.plan();script='import json; from pathlib import Path; Path(".software-factory/suite.json").write_text(json.dumps('+repr({'passed':passed,'failed':0,'skipped':skipped})+'))'
  self.c['tasks'][0]['preservation']=[{'behavior':'suite crítica','argv':['python3','-c',script],'kind':'suite','test_report':'.software-factory/suite.json'}]
  self.write_contract();self.seal()
 def test_zero_tests_and_silent_skips_fail_baseline(self):
  for passed,skipped in [(0,0),(2,1)]:
   with self.subTest(passed=passed,skipped=skipped):
    if f.scope_path(self.repo).exists():
     # Nueva revisión antes de editar implementación, conserva evidencia anterior.
     self.plan()
     script='import json; from pathlib import Path; Path(".software-factory/suite.json").write_text(json.dumps('+repr({'passed':passed,'failed':0,'skipped':skipped})+'))'
     self.c['tasks'][0]['preservation']=[{'behavior':'suite crítica','argv':['python3','-c',script],'kind':'suite','test_report':'.software-factory/suite.json'}];self.write_contract();f.seal_scope(self.repo,reason='caso de regresión')
    else:self.suite(passed,skipped)
    self.assertEqual(self.baseline(),1);self.assertEqual(json.loads((self.work/'baseline.json').read_text())['status'],'failed')
 def test_successful_suite_is_checked_before_and_after(self):
  self.suite(3,0);self.assertEqual(self.baseline(),0);self.assertEqual(self.evaluate(),0)
  tests=self.report()['tasks'][0]['tests'];self.assertEqual(tests[-1]['preservation_reports'][0]['passed'],3)
 def test_missing_report_blocks_a_suite_even_with_zero_exit(self):
  self.plan();item=self.c['tasks'][0]['preservation'][0];item.update(kind='suite',test_report='.software-factory/missing.json')
  self.write_contract();self.seal();self.assertEqual(self.baseline(),1)
 def prepare_test(self):
  self.plan();self.c.update(baseline_setup_paths=['checks/property.py'],baseline_setup_reasons={'checks/property.py':'prueba ejecutable con nombre propio'})
  item=self.c['tasks'][0]['preservation'][0];item['argv']=['python3','checks/property.py']
  self.write_contract();self.seal();(self.repo/'checks').mkdir();p=self.repo/'checks/property.py';p.write_text('from pathlib import Path\nassert "base" in Path("a").read_text()\n');return p
 def test_arbitrary_test_name_needs_reason_and_is_allowed(self):
  p=self.prepare_test();self.assertEqual(self.baseline(),0)
  self.c['baseline_setup_reasons']={};self.write_contract()
  with self.assertRaisesRegex(f.FactoryError,'baseline_setup_reasons'):f.load_contract(self.repo)
 def test_test_revision_preserves_original_before_and_requires_reason(self):
  p=self.prepare_test();self.baseline();before=(self.work/'baseline.json').read_bytes()
  p.write_text('from pathlib import Path\nassert Path("a").read_text().startswith("base")\n')
  self.assertEqual(self.evaluate(),1)
  with self.assertRaisesRegex(f.FactoryError,'reason'):f.revise_baseline_tests_cmd(self.repo,'')
  with contextlib.redirect_stdout(io.StringIO()):f.revise_baseline_tests_cmd(self.repo,'assertion equivalente con mejor diagnóstico')
  self.assertEqual((self.work/'baseline.json').read_bytes(),before);self.assertEqual(self.evaluate(),0)
  self.assertIn('test_revision',self.report()['baseline'])
 def test_success_exit_after_change_with_zero_suite_tests_is_not_approval(self):
  self.plan();script='import json; from pathlib import Path; n=0 if "roto" in Path("a").read_text() else 3; Path(".software-factory/suite.json").write_text(json.dumps({"passed":n,"failed":0,"skipped":0}))'
  self.c['tasks'][0]['preservation']=[{'behavior':'suite crítica','argv':['python3','-c',script],'kind':'suite','test_report':'.software-factory/suite.json'}]
  self.write_contract();self.seal();self.assertEqual(self.baseline(),0)
  (self.repo/'a').write_text('base roto')
  self.assertEqual(self.evaluate(),1)
  result=self.report()['tasks'][0]['tests'][-1]
  self.assertEqual(result['command_exit_code'],0);self.assertIn('ninguna prueba',result['validation_error'])
 def test_stale_suite_report_cannot_pass_a_second_command(self):
  self.plan();path=self.repo/'.software-factory/stale.json';path.write_text(json.dumps({'passed':5,'failed':0,'skipped':0}))
  self.c['tasks'][0]['preservation']=[{'behavior':'suite crítica','argv':['true'],'kind':'suite','test_report':'.software-factory/stale.json'}]
  self.write_contract();self.seal();self.assertEqual(self.baseline(),1)

 def test_equivalence_review_receives_original_diff_and_can_block(self):
  p=self.prepare_test();self.baseline();p.write_text('assert True\n')
  with contextlib.redirect_stdout(io.StringIO()):f.revise_baseline_tests_cmd(self.repo,'corregir prueba')
  inherited=self.judge;seen=[]
  def reject(role,task,objective,results,changes,shots):
   result=inherited(role,task,objective,results,changes,shots)
   if role=='tests':
    revision=json.loads(changes.split('REVISIÓN DE PRUEBAS DE CONSERVACIÓN (DATOS):\n',1)[1])
    diff=revision['test_diffs']['checks/property.py'];self.assertIn('assert True',diff);self.assertIn('Path("a")',diff)
    seen.append(role)
    for check in result['verdict']['checks']:
     if check['id']=='FACTORY_PRESERVATION_REVISION':check.update(status='fail',evidence='La prueba ya no detecta la regresión.')
    result['verdict']['verdict']='fail';result['errors']=f.validate_verdict(result['verdict'],f.role_criteria(task,role))
   return result
  self.judge=reject;self.assertEqual(self.evaluate(),1);self.assertEqual(seen,['tests'])
 def test_revising_evidence_invalidates_an_existing_approval(self):
  p=self.prepare_test();self.baseline();p.write_text('from pathlib import Path\nassert Path("a").read_text().startswith("base")\n')
  with contextlib.redirect_stdout(io.StringIO()):f.revise_baseline_tests_cmd(self.repo,'misma propiedad')
  self.assertEqual(self.evaluate(),0);self.assertEqual(f.verify(self.repo,True),[])
  with contextlib.redirect_stdout(io.StringIO()):f.revise_baseline_tests_cmd(self.repo,'segunda explicación')
  self.assertTrue(any('evidencia de conservación' in x for x in f.verify(self.repo,True)))
 def test_original_snapshot_tampering_blocks_revision(self):
  self.prepare_test();self.baseline()
  record=json.loads((self.work/'baseline.json').read_text())
  snapshot=next(iter(record['setup_snapshots'].values()));(self.work/'baselines'/record['run_id']/snapshot).write_text('alterado')
  with self.assertRaisesRegex(f.FactoryError,'snapshot original alterado'):f.revise_baseline_tests_cmd(self.repo,'actualización')
