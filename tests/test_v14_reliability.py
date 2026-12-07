"""Regresiones de la sesión: sin API real ni remoto de producción."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('factory_v14',Path(__file__).resolve().parents[1]/'factory.py')
f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)

class V14(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.repo=Path(self.tmp.name)/'proyecto con espacios ñ';self.repo.mkdir()
  self.git('init','-qb','main');self.git('config','user.name','test');self.git('config','user.email','test@example.invalid')
  (self.repo/'a').write_text('base');(self.repo/'.gitignore').write_text('.software-factory/\nignored.csv\n')
  self.git('add','.');self.git('commit','-qm','base')
  self.id='s-v14';self.token=f.WORK_ID.set(self.id);self.addCleanup(f.WORK_ID.reset,self.token)
  self.addCleanup(f.ACTIVE_REPORT.set,None);self.addCleanup(f.AUDIT_DIR.set,None)
  self.work=self.repo/'.software-factory/work'/self.id;self.work.mkdir(parents=True)
  self.c={'version':1,'request':'verificar a','objective':'a correcto','backlog_id':'T-37','tasks':[{'id':'T-1','criteria':[{'id':'C-1','text':'a correcto'}],'tests':[['grep','base','a']]}]}
  self.write_contract()
 def git(self,*args):return subprocess.check_output(['git','-C',str(self.repo),*args],stderr=subprocess.STDOUT).decode().strip()
 def write_contract(self): (self.work/'contract.json').write_text(json.dumps(self.c))
 def seal(self):f.ensure_owner(self.repo,True);f.seal_scope(self.repo)
 def judge(self,role,task,*args):
  return {'role':role,'provider':f.PROVIDER,'endpoint':f.ENDPOINT,'requested_model':f.MODEL,'reported_model':f.MODEL,'billing_source':'go','usage':{'opencode':{'billing_source':'go'},'prompt_tokens':1,'completion_tokens':1},'errors':[],'verdict':{'verdict':'pass','score':9,'blocking':[],'checks':[{'id':c['id'],'status':'pass','evidence':'test'} for c in f.role_criteria(task,role)]}}
 def evaluate(self,post=None):
  with contextlib.redirect_stdout(io.StringIO()),patch.dict(os.environ,{'FACTORY_SPLIT_JUDGES':'1'}):
   if post:
    with patch.object(f,'api_key',return_value='test-key'),patch('requests.post',side_effect=post):return f.evaluate(self.repo,True)
   with patch.object(f,'call_judge',side_effect=self.judge):return f.evaluate(self.repo,True)
 def report(self):return json.loads((self.work/'report.json').read_text())
 def response(self,content='',finish='length',status=200):
  return SimpleNamespace(status_code=status,json=lambda:{'model':f.MODEL,'usage':{'opencode':{'billing_source':'go'},'prompt_tokens':123,'completion_tokens':3000,'completion_tokens_details':{'reasoning_tokens':3000}},'choices':[{'finish_reason':finish,'message':{'content':content}}]})
 def test_data_and_specs_changes_invalidate_approval(self):
  for area in ('data','specs'):
   (self.repo/area).mkdir();(self.repo/area/'input.json').write_text('{}')
  self.git('add','.');self.git('commit','-qm','inputs');self.seal()
  self.assertEqual(self.evaluate(),0);self.assertEqual(f.verify(self.repo,True),[])
  for area in ('data','specs'):
   path=self.repo/area/'input.json';path.write_text('{"changed":true}')
   self.assertTrue(f.verify(self.repo,True));path.write_text('{}')
   self.assertEqual(f.verify(self.repo,True),[])
 def test_ignored_required_input_is_hashed_and_checked(self):
  (self.repo/'ignored.csv').write_text('original')
  self.c['tasks'][0]['required_files']=['ignored.csv'];self.write_contract();self.seal()
  self.assertEqual(self.evaluate(),0);self.assertEqual(f.verify(self.repo,True),[])
  (self.repo/'ignored.csv').write_text('changed')
  self.assertTrue(any('entradas obligatorias' in x for x in f.verify(self.repo,True)))
 def test_missing_input_stops_before_tests_and_api(self):
  self.c['tasks'][0]['required_files']=['ignored.csv'];self.write_contract();self.seal()
  with patch.object(f,'run_tests') as tests:
   self.assertEqual(self.evaluate(),1);tests.assert_not_called()
 def test_configuration_change_invalidates_approval(self):
  self.seal();self.assertEqual(self.evaluate(),0)
  with patch.dict(os.environ,{'FACTORY_GOAL_MAX_OUTPUT_TOKENS':'7000'}):
   self.assertTrue(any('configuración' in x for x in f.verify(self.repo,True)))
 def test_dirty_evaluation_cannot_publish_old_head(self):
  self.seal();(self.repo/'a').write_text('base modified');self.assertEqual(self.evaluate(),0)
  remote=Path(self.tmp.name)/'remote.git';subprocess.run(['git','init','--bare','-q',str(remote)],check=True)
  self.git('remote','add','origin',str(remote))
  with contextlib.redirect_stdout(io.StringIO()):self.assertEqual(f.publish_cmd(self.repo,SimpleNamespace(branch='main',remote='origin')),1)
  self.assertEqual(subprocess.check_output(['git','ls-remote',str(remote)]),b'')
 def test_commit_after_evaluation_requires_reevaluation(self):
  self.seal();self.assertEqual(self.evaluate(),0)
  self.git('commit','--allow-empty','-qm','different commit')
  self.assertTrue(any('commit' in x for x in f.verify(self.repo,True)))
 def test_truncated_and_empty_responses_are_charged_and_archived(self):
  self.seal()
  for finish in ('length','stop'):
   with self.subTest(finish=finish):
    self.assertEqual(self.evaluate(lambda *a,**kw:self.response(finish=finish)),1)
    r=self.report();self.assertEqual(r['judge_token_budget']['used'],3123)
    self.assertEqual(len(r['judge_attempts']),1)
    self.assertEqual(r['failure_kind'],'output_limit' if finish=='length' else 'empty_response')
    files=list((self.work/'runs'/r['run_id']).glob('judge-response-*.json'))
    self.assertEqual(len(files),1);self.assertNotIn('test-key',files[0].read_text())
 def test_same_technical_failure_stops_third_call(self):
  self.seal();calls=[]
  def post(*args,**kw):calls.append(kw['json']);return self.response()
  for _ in range(3):self.assertEqual(self.evaluate(post),1)
  self.assertEqual(len(calls),2);self.assertEqual(self.report()['failure_kind'],'retry_blocked')
 def test_successful_real_transport_not_charged_twice(self):
  self.seal()
  def post(*args,**kw):
   text=kw['json']['messages'][1]['content'];criteria=json.loads(text.split('CRITERIOS: ',1)[1].split('\n',1)[0])
   v={'verdict':'pass','score':9,'blocking':[],'checks':[{'id':c['id'],'status':'pass','evidence':'test'} for c in criteria]}
   return self.response(json.dumps(v),'stop')
  self.assertEqual(self.evaluate(post),0);r=self.report()
  self.assertEqual(r['judge_token_budget']['used'],3123*4)
  with contextlib.redirect_stdout(io.StringIO()) as out:f.usage_cmd(self.repo)
  totals=json.loads(out.getvalue())['judges_by_model'][f.MODEL]
  self.assertEqual(totals['calls'],4);self.assertEqual(totals['output'],12000)
 def test_test_report_rejects_unexpected_skips(self):
  report='.software-factory/results.json'
  self.c['tasks'][0].update(test_report=report,tests=[['python3','-c',"from pathlib import Path; Path('.software-factory/results.json').write_text('{\"passed\":1,\"failed\":0,\"skipped\":1}')"]])
  self.write_contract();self.seal();self.assertEqual(self.evaluate(),1)
  self.assertIn('omisiones',self.report()['errors'][0])
 def test_annotation_requires_explicit_backlog_mapping(self):
  (self.repo/'specs').mkdir();path=self.repo/'specs/backlog.md'
  text='| ID | Unidad | Prioridad | Estado | Notas |\n| T-01 | otra | Alta | HECHO | |\n| T-37 | actual | Alta | PENDIENTE | |\n';path.write_text(text)
  with self.assertRaisesRegex(f.FactoryError,'backlog_id'):f.annotate_cmd(self.repo,'T-01','blocked','note')
  self.assertEqual(path.read_text(),text)
  with contextlib.redirect_stdout(io.StringIO()):f.annotate_cmd(self.repo,'T-37','BLOQUEADO','note')
  self.assertIn('| T-01 | otra | Alta | HECHO | |',path.read_text())
 def make_checkout(self):
  dest=self.repo/'.software-factory/checkouts/unit';dest.parent.mkdir(parents=True,exist_ok=True)
  self.git('worktree','add','-qb','factory/unit',str(dest))
  subprocess.check_call(['git','-C',str(dest),'commit','--allow-empty','-qm','unmerged'])
  src=dest/'.software-factory/work'/self.id;src.mkdir(parents=True)
  (src/'new.json').write_text('new');(self.work/'old.json').write_text('old')
  (dest/'.software-factory/owner.json').write_text(json.dumps({'work_id':self.id}))
  return dest,src
 def test_end_work_keeps_branch_checkout_and_merges_evidence(self):
  dest,src=self.make_checkout();f.end_work(dest)
  self.assertTrue(dest.exists());self.assertTrue(self.git('branch','--list','factory/unit'))
  self.assertEqual((self.work/'new.json').read_text(),'new');self.assertTrue((self.work/'old.json').exists())
  self.assertFalse((dest/'.software-factory/owner.json').exists())
 def test_explicit_cleanup_keeps_unmerged_branch(self):
  dest,src=self.make_checkout();f.end_work(dest)
  with contextlib.redirect_stdout(io.StringIO()):f._prune_own_worktree(dest)
  self.assertFalse(dest.exists());self.assertTrue(self.git('branch','--list','factory/unit'))
  self.assertEqual((self.work/'new.json').read_text(),'new')
 def test_conflicting_immutable_run_prevents_release(self):
  dest,src=self.make_checkout()
  for d,text in ((src,'new'),(self.work,'old')):
   p=d/'runs/run/report.json';p.parent.mkdir(parents=True);p.write_text(text)
  with self.assertRaisesRegex(f.FactoryError,'Conflicto'):f.end_work(dest)
  self.assertTrue(dest.exists());self.assertTrue((dest/'.software-factory/owner.json').exists())
 def test_existing_branch_can_be_resumed_with_new_id(self):
  self.seal();f.end_work(self.repo);self.git('branch','factory/existing')
  f.WORK_ID.set('s-new-session')
  with contextlib.redirect_stdout(io.StringIO()):f.resume_work_cmd(self.repo,'resume','factory/existing',self.id,'adopción autorizada')
  dest=self.repo/'.software-factory/checkouts/resume/.software-factory/work/s-new-session'
  self.assertTrue((dest/'contract.json').exists());self.assertFalse((dest/'report.json').exists())
  self.assertTrue((dest/'prior-unit/scope.json').exists())
  self.assertEqual(json.loads((dest/'resume.json').read_text())['base_head'],self.git('rev-parse','main'))

 def test_goal_output_limit_is_bounded_and_fingerprinted(self):
  self.assertEqual(f.output_limit('goal'),6000)
  for value in ('0','20000','not-a-number'):
   with patch.dict(os.environ,{'FACTORY_GOAL_MAX_OUTPUT_TOKENS':value}):
    with self.assertRaises(f.FactoryError):f.judge_fingerprint()
 def test_technical_retry_reuses_tests_for_identical_inputs(self):
  self.seal();original=f.run_tests;count=[]
  def runner(*args):count.append(1);return original(*args)
  with patch.object(f,'run_tests',side_effect=runner):
   self.assertEqual(self.evaluate(lambda *a,**kw:self.response()),1)
   self.assertEqual(self.evaluate(lambda *a,**kw:self.response()),1)
  self.assertEqual(len(count),1)
  self.assertIn('reused_from_run',self.report()['tasks'][0]['tests'][0])
 def test_usage_includes_failed_calls(self):
  self.seal();self.assertEqual(self.evaluate(lambda *a,**kw:self.response()),1)
  with contextlib.redirect_stdout(io.StringIO()) as out:f.usage_cmd(self.repo)
  r=json.loads(out.getvalue());self.assertEqual(r['judges_by_model'][f.MODEL]['output'],3000)
 def test_allowed_skip_summary_is_archived_and_verified(self):
  self.c['tasks'][0].update(test_report='.software-factory/results.json',max_skipped=1,tests=[['python3','-c',"from pathlib import Path; Path('.software-factory/results.json').write_text('{\"passed\":1,\"failed\":0,\"skipped\":1}')"]])
  self.write_contract();self.seal();self.assertEqual(self.evaluate(),0)
  r=self.report();self.assertEqual(r['tasks'][0]['test_summary']['skipped'],1)
  self.assertEqual(f.verify(self.repo,True),[])
  archive=self.work/'runs'/r['run_id']/'T-1-test-summary.json';archive.write_text('{}')
  self.assertTrue(any('resumen de pruebas' in x for x in f.verify(self.repo,True)))
 def test_vitest_report_shape_is_accepted_and_counted(self):
  # El reporter JSON de vitest escribe numPassedTests/numFailedTests/
  # numPendingTests; el contrato declara passed/failed/skipped (P316/P363).
  self.c['tasks'][0].update(test_report='.software-factory/results.json',tests=[['python3','-c',"from pathlib import Path; Path('.software-factory/results.json').write_text('{\"numPassedTests\":5,\"numFailedTests\":0,\"numPendingTests\":0,\"numTotalTests\":5}')"]])
  self.write_contract();self.seal();self.assertEqual(self.evaluate(),0)
  self.assertEqual(self.report()['tasks'][0]['test_summary']['passed'],5)
 def test_vitest_report_with_failures_is_rejected(self):
  self.c['tasks'][0].update(test_report='.software-factory/results.json',tests=[['python3','-c',"from pathlib import Path; Path('.software-factory/results.json').write_text('{\"numPassedTests\":3,\"numFailedTests\":1,\"numPendingTests\":0}')"]])
  self.write_contract();self.seal();self.assertEqual(self.evaluate(),1)
 def test_unrecognized_report_shape_is_still_rejected(self):
  self.c['tasks'][0].update(test_report='.software-factory/results.json',tests=[['python3','-c',"from pathlib import Path; Path('.software-factory/results.json').write_text('{\"total\":5}')"]])
  self.write_contract();self.seal();self.assertEqual(self.evaluate(),1)
 def test_evidence_only_preserves_approval(self):
  self.seal();self.assertEqual(self.evaluate(),0)
  with contextlib.redirect_stdout(io.StringIO()):f.annotate_cmd(self.repo,'T-1','verified','fact measured',True)
  self.assertEqual(f.verify(self.repo,True),[])
 def test_mutable_evidence_conflict_preserves_both_versions(self):
  dest,src=self.make_checkout();(src/'old.json').write_text('new version')
  f.end_work(dest)
  self.assertEqual((self.work/'old.json').read_text(),'new version')
  versions=list((self.work/'.previous').glob('*/old.json'))
  self.assertEqual(len(versions),1);self.assertEqual(versions[0].read_text(),'old')

if __name__=='__main__':unittest.main()
