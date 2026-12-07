import datetime as dt
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('factory_reliability',Path(__file__).resolve().parents[1]/'factory.py')
f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
class ReliabilityFixes(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.repo=Path(self.tmp.name)/'proyecto con ñ';self.repo.mkdir()
  self.git('init','-q');self.git('config','user.name','test');self.git('config','user.email','test@example.invalid')
  (self.repo/'a').write_text('a');self.git('add','a');self.git('commit','-qm','initial')
 def git(self,*args):
  return subprocess.check_output(['git','-C',str(self.repo),*args],stderr=subprocess.STDOUT)
 def test_gc_preserves_registered_worktrees_and_recovers_unregistered_data(self):
  co=self.repo/'.software-factory/checkouts';co.mkdir(parents=True)
  live=co/'copia á con espacios';self.git('worktree','add','-qb','live',str(live))
  (live/'evidencia.txt').write_text('trabajo no guardado')
  lost=co/'unregistered';lost.mkdir();(lost/'report.json').write_text('evidencia única')
  with contextlib.redirect_stdout(io.StringIO()) as out:f.gc_cmd(self.repo,False,6)
  self.assertNotIn(str(live),json.loads(out.getvalue())['broken_checkouts'])
  with contextlib.redirect_stdout(io.StringIO()):f.gc_cmd(self.repo,True,6)
  self.assertEqual((live/'evidencia.txt').read_text(),'trabajo no guardado')
  recovered=list((self.repo/'.software-factory/recovered-checkouts').glob('*/unregistered/report.json'))
  self.assertEqual(len(recovered),1);self.assertEqual(recovered[0].read_text(),'evidencia única')
 def test_gc_git_failure_prevents_any_cleanup(self):
  co=self.repo/'.software-factory/checkouts/lost';co.mkdir(parents=True)
  (co/'data').write_text('safe')
  with patch.object(f,'git',side_effect=f.FactoryError('git unavailable')):
   with self.assertRaises(f.FactoryError):f.gc_cmd(self.repo,True,6)
  self.assertTrue((co/'data').exists())
 def test_gc_does_not_reclaim_existing_work_based_on_age(self):
  root=self.repo/'.software-factory';work=root/'checkouts/live/.software-factory/work/s-existing'
  work.mkdir(parents=True);(work/'contract.json').write_text('{}')
  owner=root/'owner.json'
  owner.write_text(json.dumps({'work_id':'s-existing','created_at':(dt.datetime.now(dt.timezone.utc)-dt.timedelta(hours=24)).isoformat()}))
  with contextlib.redirect_stdout(io.StringIO()) as out:f.gc_cmd(self.repo,False,6)
  self.assertEqual(json.loads(out.getvalue())['orphan_reservations'],[])
 def test_old_approval_cannot_be_published_as_new_policy(self):
  work=self.repo/'.software-factory/work/s-policy';work.mkdir(parents=True)
  c={'version':1,'request':'prueba','objective':'prueba','tasks':[{'id':'T-1','criteria':[{'id':'C-1','text':'prueba'}],'tests':[['bash','-c','true']]}]}
  (work/'contract.json').write_text(json.dumps(c))
  token=f.WORK_ID.set('s-policy')
  def judge(role,task,*args):
   return {'role':role,'provider':f.PROVIDER,'endpoint':f.ENDPOINT,'requested_model':f.MODEL,'reported_model':f.MODEL,'billing_source':'go','errors':[],'verdict':{'verdict':'pass','score':9,'blocking':[],'checks':[{'id':v['id'],'status':'pass','evidence':'verified'} for v in f.role_criteria(task,role)]}}
  try:
   with contextlib.redirect_stdout(io.StringIO()),patch.dict('os.environ',{'FACTORY_SPLIT_JUDGES':'1'}),patch.object(f,'call_judge',side_effect=judge):
    f.ensure_owner(self.repo,claim=True)
    f.seal_scope(self.repo)
    self.assertEqual(f.evaluate(self.repo,True),0)
    self.assertEqual(f.verify(self.repo,True),[])
   report=json.loads((work/'report.json').read_text());report.pop('test_runner_policy')
   (work/'report.json').write_text(json.dumps(report))
   (work/'runs'/report['run_id']/'report.json').write_text(json.dumps(report))
   self.assertTrue(any('política anterior' in err for err in f.verify(self.repo,True)))
  finally:f.WORK_ID.reset(token)
 def test_failed_pipeline_and_early_failure_cannot_turn_green(self):
  for script in ['false | tail -3','false; echo success','exit 7 | cat']:
   with self.subTest(script=script):
    result=f.run_tests(self.repo,{'tests':[['bash','-c',script],['touch','should-not-run']]})
    self.assertNotEqual(result[0]['exit_code'],0);self.assertEqual(len(result),1)
    self.assertFalse((self.repo/'should-not-run').exists())
 def test_bash_script_pipeline_is_protected(self):
  (self.repo/'check.sh').write_text('false | tail -3\n')
  result=f.run_tests(self.repo,{'tests':[['bash','check.sh']]})
  self.assertNotEqual(result[0]['exit_code'],0)
 def test_green_pipeline_remains_green(self):
  argv=['bash','-c','printf hello | cat']
  result=f.run_tests(self.repo,{'tests':[argv]})[0]
  self.assertEqual(result['exit_code'],0);self.assertEqual(result['argv'],argv)
  self.assertIn('pipefail',result['execution_argv'])
 def test_sh_pipeline_rejected(self):
  with self.assertRaisesRegex(f.FactoryError,'pipelines'):
   f.run_tests(self.repo,{'tests':[['sh','-c','false | tail -3']]})
