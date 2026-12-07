"""Decisiones por evidencia, calibración efectiva y métricas sin API real."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch
import test_v14_reliability as base
f=base.f

class V18(unittest.TestCase):
 setUp=base.V14.setUp
 git=base.V14.git
 write_contract=base.V14.write_contract
 seal=base.V14.seal
 evaluate=base.V14.evaluate
 judge=base.V14.judge
 report=base.V14.report
 def verdict(self):return {'verdict':'pass','blocking':[],'checks':[{'id':'C-1','status':'pass','evidence':'prueba ejecutada'}]}
 def response(self,v):return {'model':f.MODEL,'usage':{'opencode':{'billing_source':'go'}},'choices':[{'message':{'content':json.dumps(v)}}]}
 def test_score_never_overrides_criteria_or_blockers(self):
  v=self.verdict();self.assertEqual(f.validate_verdict(v,self.c['tasks'][0]['criteria']),[])
  for score in (0,7,10,None):
   v['score']=score;self.assertEqual(f.validate_verdict(v,self.c['tasks'][0]['criteria']),[])
  v['blocking']=['bug real'];self.assertTrue(f.validate_verdict(v,self.c['tasks'][0]['criteria']))
  v['blocking']=[];v['checks'][0]['status']='unknown';self.assertTrue(f.validate_verdict(v,self.c['tasks'][0]['criteria']))
 def test_single_and_combined_low_score_do_not_trigger_extra_calls(self):
  v=self.verdict();v['score']=5
  with patch.object(f,'request_judge',return_value=self.response(v)) as request:
   result=f.call_judge('quality',self.c['tasks'][0],'objetivo',[],'diff',[])
  self.assertEqual(request.call_count,1);self.assertEqual(result['errors'],[])
  with patch.object(f,'request_judge',return_value=self.response({'tests':v,'quality':v})) as request:
   results=f.call_judge_combined(['tests','quality'],self.c['tasks'][0],'objetivo',[],'diff',[])
  self.assertEqual(request.call_count,1);self.assertTrue(all(not r['errors'] for r in results))
 def test_declared_high_risk_cannot_use_reduced_profile(self):
  task=self.c['tasks'][0];task.update(risk_level='high',risk_reason='migración de datos',review_profile='focused');self.write_contract()
  with self.assertRaisesRegex(f.FactoryError,'high requiere'):f.load_contract(self.repo)
  task['review_profile']='full';self.write_contract();f.load_contract(self.repo)
  task['risk_reason']='';self.write_contract()
  with self.assertRaisesRegex(f.FactoryError,'risk_reason'):f.load_contract(self.repo)
 def test_timing_is_disjoint_and_finalized(self):
  report={}
  with patch.object(f.time,'monotonic',side_effect=[1,4,9]):
   f.advance_timing(report,'preparando');f.advance_timing(report,'pruebas');f.advance_timing(report,None)
  self.assertEqual(report['phase_seconds'],{'preparando':3,'pruebas':5});self.assertNotIn('_phase_clock',report)
 def test_evaluation_emits_timings_and_metrics_deduplicate_archives(self):
  self.seal();self.assertEqual(self.evaluate(),0)
  r=self.report();self.assertGreaterEqual(r['duration_seconds'],0)
  self.assertNotIn('_phase_clock',r);self.assertIn('pruebas',r['phase_seconds'])
  with contextlib.redirect_stdout(io.StringIO()):f.start_work_cmd(self.repo,'copy',None,False)
  out=io.StringIO()
  with contextlib.redirect_stdout(out):self.assertEqual(f.metrics_cmd(self.repo),0)
  m=json.loads(out.getvalue());self.assertEqual(m['runs'],1);self.assertEqual(m['timed_runs'],1)
  self.assertGreaterEqual(m['evaluation_seconds'],sum(m['phase_seconds'].values())-0.001)
 def test_historical_metrics_do_not_invent_timings(self):
  path=self.work/'runs'/'old'/'report.json';path.parent.mkdir(parents=True)
  path.write_text(json.dumps({'run_id':'old','status':'failed','failure_kind':'provider_error'}))
  out=io.StringIO()
  with contextlib.redirect_stdout(out):f.metrics_cmd(self.repo)
  m=json.loads(out.getvalue());self.assertEqual(m['runs_without_timing'],1);self.assertEqual(m['evaluation_seconds'],0)
 def test_calibration_uses_effective_rejection_and_global_goal(self):
  judge={'role':'tests','verdict':self.verdict(),'errors':['evidencia insuficiente']}
  r={'tasks':[{'judges':[judge]}]}
  self.assertEqual(f._stored_role_verdict(r,'tests'),'fail')
  judge['errors']=[];self.assertEqual(f._stored_role_verdict(r,'tests'),'pass')
  r['goal_judge']={'verdict':self.verdict(),'errors':[]}
  self.assertEqual(f._stored_role_verdict(r,'goal'),'pass')
  r['goal_judge']['verdict']['blocking']=['falta requisito']
  self.assertEqual(f._stored_role_verdict(r,'goal'),'fail')
