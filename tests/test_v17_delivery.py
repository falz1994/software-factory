"""Una entrega conserva su identidad y prepara evidencia antes de los jueces."""
import contextlib
import io
import json
import os
import unittest
from unittest.mock import patch
import test_v14_reliability as base
f=base.f

class V17(unittest.TestCase):
 setUp=base.V14.setUp
 git=base.V14.git
 write_contract=base.V14.write_contract
 seal=base.V14.seal
 evaluate=base.V14.evaluate
 judge=base.V14.judge
 report=base.V14.report
 def plan(self):
  self.c.update(planning_version=17,delivery_id='resultado-completo',post_deploy_checks=['Comprobar versión y comportamiento publicado'])
  self.c['tasks'][0].update(review_profile='focused')
  self.c['tasks'][0]['criteria'][0]['evidence_tests']=[0]
  self.write_contract()
 def bad_judge(self,role,task,*args):
  r=self.judge(role,task,*args);r['errors']=['falta evidencia'];r['verdict'].update(verdict='fail',score=5,blocking=['falta evidencia']);return r
 def reject(self):
  with contextlib.redirect_stdout(io.StringIO()),patch.dict(os.environ,{'FACTORY_SPLIT_JUDGES':'1'}),patch.object(f,'call_judge',side_effect=self.bad_judge):return f.evaluate(self.repo,True)
 def test_plan_requires_executable_evidence_and_valid_references(self):
  self.plan()
  for refs in ([],[1],[-1],[True],[0,0]):
   with self.subTest(refs=refs):
    self.c['tasks'][0]['criteria'][0]['evidence_tests']=refs;self.write_contract()
    with self.assertRaises(f.FactoryError):f.load_contract(self.repo)
 def test_profiles_and_delivery_identity_are_explicit(self):
  self.plan();del self.c['tasks'][0]['review_profile'];self.write_contract()
  with self.assertRaisesRegex(f.FactoryError,'review_profile'):f.load_contract(self.repo)
  self.c['tasks'][0]['review_profile']='focused';del self.c['delivery_id'];self.write_contract()
  with self.assertRaisesRegex(f.FactoryError,'delivery_id'):f.load_contract(self.repo)
 def test_future_deployment_is_not_a_local_criterion(self):
  self.plan();self.c['tasks'][0]['criteria'][0]['phase']='post_deploy';self.write_contract()
  with self.assertRaisesRegex(f.FactoryError,'post_deploy_checks'):f.load_contract(self.repo)
 def test_plan_metadata_survives_sealing_and_global_review(self):
  self.plan();self.seal();c,scope=f.evaluation_contract(self.repo,True)
  for key in ('planning_version','delivery_id','post_deploy_checks'):self.assertEqual(c[key],self.c[key]);self.assertEqual(scope[key],self.c[key])
  self.assertEqual(self.evaluate(),0);self.assertEqual(self.report()['delivery_id'],self.c['delivery_id'])
 def test_identity_cannot_be_changed_by_scope_revision(self):
  self.plan();self.seal();self.c['delivery_id']='otra';self.write_contract()
  with self.assertRaisesRegex(f.FactoryError,'identidad'):f.seal_scope(self.repo,reason='revisión')
 def test_two_rejections_survive_changed_scope_and_block_before_tests(self):
  self.plan();self.seal();self.assertEqual(self.reject(),1)
  self.c['objective']='mismo resultado, evidencia corregida';self.write_contract();f.seal_scope(self.repo,reason='aclarar evidencia')
  self.assertEqual(self.reject(),1)
  with patch.object(f,'run_tests') as tests:
   self.assertEqual(self.evaluate(),1);tests.assert_not_called()
  self.assertEqual(self.report()['failure_kind'],'delivery_retry_blocked')
  with patch.dict(os.environ,{'FACTORY_ALLOW_RETRY':'1'}):self.assertEqual(self.evaluate(),0)
 def test_changing_work_id_does_not_reset_delivery_rejections(self):
  self.plan();self.seal();self.reject();self.c['objective']='corregido';self.write_contract();f.seal_scope(self.repo,reason='corregir');self.reject()
  token=f.WORK_ID.set('s-nuevo-checkout')
  try:
   with contextlib.redirect_stdout(io.StringIO()):f.start_work_cmd(self.repo,'nuevo',None,False)
   checkout=self.repo/'.software-factory/checkouts/nuevo';work=f.control_dir(checkout);work.mkdir(parents=True,exist_ok=True)
   (work/'contract.json').write_text(json.dumps(self.c));f.seal_scope(checkout)
   with contextlib.redirect_stdout(io.StringIO()),patch.object(f,'request_judge') as judge:
    self.assertEqual(f.evaluate(checkout,True),1);judge.assert_not_called()
   self.assertEqual(json.loads((work/'report.json').read_text())['failure_kind'],'delivery_retry_blocked')
  finally:f.WORK_ID.reset(token)
 def test_historical_contracts_are_still_readable(self):
  self.assertEqual(f.load_contract(self.repo)['version'],1)
 def test_focused_combined_review_keeps_requirement_rubric(self):
  self.plan();task=self.c['tasks'][0]
  def inspect(payload,role):
   self.assertIn(f.RUBRICS['requirements'],payload['messages'][1]['content'])
   raise f.FactoryError('inspeccionado sin API')
  with patch.object(f,'request_judge',side_effect=inspect),self.assertRaisesRegex(f.FactoryError,'inspeccionado'):
   f.call_judge_combined(['tests','quality'],task,'objetivo',[], 'cambios',[])
