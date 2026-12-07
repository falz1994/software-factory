"""Regresiones de la cola nocturna: aislamiento y reutilización exacta."""
import contextlib
import io
import json
import os
import unittest
from unittest.mock import patch
import test_v14_reliability as base
f=base.f

class V16(unittest.TestCase):
 setUp=base.V14.setUp
 git=base.V14.git
 write_contract=base.V14.write_contract
 seal=base.V14.seal
 evaluate=base.V14.evaluate
 judge=base.V14.judge
 report=base.V14.report
 def preflight(self):
  with contextlib.redirect_stdout(io.StringIO()):return f.preflight_cmd(self.repo)
 def counter(self):
  self.c['tasks'][0]['tests']=[['python3','-c','from pathlib import Path; p=Path(".software-factory/count"); p.write_text(str(int(p.read_text())+1) if p.exists() else "1")']]
  self.write_contract();self.seal()
 def test_checkouts_are_siblings_and_foreign_reservation_is_untouched(self):
  foreign={'work_id':'foreign','created_at':'2026-12-02T00:00:00+00:00'}
  f.owner_path(self.repo).write_text(json.dumps(foreign))
  with contextlib.redirect_stdout(io.StringIO()):
   f.start_work_cmd(self.repo,'one',None,False)
   one=self.repo/'.software-factory/checkouts/one'
   f.start_work_cmd(one,'two',None,False)
  two=self.repo/'.software-factory/checkouts/two'
  self.assertTrue(two.is_dir());self.assertFalse((one/'.software-factory/checkouts/two').exists())
  self.assertEqual(json.loads(f.owner_path(self.repo).read_text()),foreign)
  self.assertEqual(json.loads(f.owner_path(two).read_text())['work_id'],self.id)
 def test_closed_own_unit_can_reopen_without_copy_or_new_approval(self):
  self.seal();self.assertEqual(self.evaluate(),0);f.end_work(self.repo)
  with contextlib.redirect_stdout(io.StringIO()):f.reopen_work_cmd(self.repo)
  self.assertEqual(f.verify(self.repo,True),[])
 def test_reopen_rejects_foreign_owner_and_dirty_unowned_tree(self):
  self.seal();f.end_work(self.repo)
  (self.repo/'a').write_text('dirty')
  with self.assertRaisesRegex(f.FactoryError,'cambios previos'):f.reopen_work_cmd(self.repo)
  f.owner_path(self.repo).write_text(json.dumps({'work_id':'foreign'}))
  with self.assertRaisesRegex(f.FactoryError,'Otra sesión'):f.reopen_work_cmd(self.repo)
 def test_preflight_reuses_tests_exactly_once(self):
  self.counter()
  with patch.dict(os.environ,{'FACTORY_SPLIT_JUDGES':'1'}):
   self.assertEqual(self.preflight(),0);self.assertEqual(self.evaluate(),0)
  self.assertEqual((self.repo/'.software-factory/count').read_text(),'1')
  self.assertIn('preflight_reused',self.report());self.assertEqual(f.verify(self.repo,True),[])
 def test_commit_after_preflight_forces_tests(self):
  self.counter()
  with patch.dict(os.environ,{'FACTORY_SPLIT_JUDGES':'1'}):
   self.preflight();self.git('commit','--allow-empty','-qm','changed commit');self.evaluate()
  self.assertEqual((self.repo/'.software-factory/count').read_text(),'2')
  self.assertNotIn('preflight_reused',self.report())
 def test_tampered_log_expired_receipt_or_environment_force_fresh_tests(self):
  for cause in ('log','age','env','checkout'):
   with self.subTest(cause=cause),patch.dict(os.environ,{'FACTORY_SPLIT_JUDGES':'1'}):
    if not f.scope_path(self.repo).exists():self.counter()
    self.preflight();path=self.work/'preflight/latest.json';r=json.loads(path.read_text())
    if cause=='log':(self.work/'preflight'/r['run_id']/r['tasks'][0]['tests'][0]['stdout_archive']['path']).write_text('tampered')
    if cause=='age':r['finished_at']-=601;path.write_text(json.dumps(r))
    if cause=='env':r['environment_hash']='changed';path.write_text(json.dumps(r))
    if cause=='checkout':r['repo']='/another/checkout';path.write_text(json.dumps(r))
    with patch.object(f,'run_tests',wraps=f.run_tests) as runner:self.evaluate();self.assertTrue(runner.called)
    self.assertNotIn('preflight_reused',self.report())
 def test_fresh_tests_disables_receipt(self):
  self.counter()
  with patch.dict(os.environ,{'FACTORY_SPLIT_JUDGES':'1'}):
   self.preflight();token=f.REUSE_PREFLIGHT.set(False)
   try:self.evaluate()
   finally:f.REUSE_PREFLIGHT.reset(token)
  self.assertEqual((self.repo/'.software-factory/count').read_text(),'2')
 def test_resume_adopts_clean_closed_registered_branch_in_place(self):
  with contextlib.redirect_stdout(io.StringIO()):f.start_work_cmd(self.repo,'one',None,False)
  checkout=self.repo/'.software-factory/checkouts/one';work=checkout/'.software-factory/work'/self.id;work.mkdir(parents=True,exist_ok=True)
  (work/'contract.json').write_text(json.dumps(self.c));f.seal_scope(checkout);f.end_work(checkout)
  old=self.id;token=f.WORK_ID.set('s-other-new')
  try:
   with contextlib.redirect_stdout(io.StringIO()):f.resume_work_cmd(self.repo,'unused','factory/one',old,'retomar autorizado')
   self.assertTrue((checkout/'.software-factory/work/s-other-new/prior-unit/scope.json').is_file())
   self.assertFalse((self.repo/'.software-factory/checkouts/unused').exists())
   self.assertEqual(json.loads(f.owner_path(checkout).read_text())['work_id'],'s-other-new')
  finally:f.WORK_ID.reset(token)
 def test_capture_reuse_and_tampering_invalidation(self):
  self.counter()
  self.c['tasks'][0].update(ui=True,screenshots=['.software-factory/shot.png'],capture=[['python3','-c','from pathlib import Path; p=Path(".software-factory/captures"); p.write_text(str(int(p.read_text())+1) if p.exists() else "1"); Path(".software-factory/shot.png").write_bytes(b"picture")']],visual_criteria=['C-1'])
  self.write_contract()
  with contextlib.redirect_stdout(io.StringIO()):f.seal_scope(self.repo,reason='UI autorizada')
  with patch.dict(os.environ,{'FACTORY_SPLIT_JUDGES':'1'}):
   self.preflight();self.assertEqual(self.evaluate(),0)
   self.assertEqual((self.repo/'.software-factory/captures').read_text(),'1')
   self.preflight();(self.repo/'.software-factory/shot.png').write_bytes(b'changed')
   self.assertEqual(self.evaluate(),0)
  self.assertEqual((self.repo/'.software-factory/captures').read_text(),'3')
  self.assertNotIn('preflight_reused',self.report())
 def test_required_ignored_input_invalidates_receipt(self):
  self.counter();(self.repo/'ignored.csv').write_text('original')
  self.c['tasks'][0]['required_files']=['ignored.csv'];self.write_contract()
  with contextlib.redirect_stdout(io.StringIO()):f.seal_scope(self.repo,reason='fixture autorizado')
  with patch.dict(os.environ,{'FACTORY_SPLIT_JUDGES':'1'}):
   self.preflight();(self.repo/'ignored.csv').write_text('changed');self.evaluate()
  self.assertEqual((self.repo/'.software-factory/count').read_text(),'2')
  self.assertNotIn('preflight_reused',self.report())
 def test_failed_preflight_removes_previous_receipt(self):
  self.counter();self.preflight()
  with patch.object(f,'run_tests',return_value=[{'exit_code':1}]),self.assertRaises(f.FactoryError):self.preflight()
  self.assertFalse((self.work/'preflight/latest.json').exists())
 def test_resume_refuses_active_registered_checkout(self):
  with contextlib.redirect_stdout(io.StringIO()):f.start_work_cmd(self.repo,'active',None,False)
  checkout=self.repo/'.software-factory/checkouts/active'
  f.seal_scope(checkout);f.archive_work_evidence(checkout)
  original=f.owner_path(checkout).read_bytes();token=f.WORK_ID.set('s-new-session')
  try:
   with self.assertRaisesRegex(f.FactoryError,'reserva activa'):f.resume_work_cmd(self.repo,'unused','factory/active',self.id,'retomar autorizado')
   self.assertEqual(f.owner_path(checkout).read_bytes(),original)
  finally:f.WORK_ID.reset(token)
