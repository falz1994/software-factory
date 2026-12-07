import fcntl,hashlib,json,subprocess,tarfile,unittest
from pathlib import Path
from unittest.mock import patch
import test_v21_team as base
import factory as f
import factory_recovery as r
import factory_team as t
class Recovery(unittest.TestCase):
 setUp=base.Team.setUp
 git=base.Team.git
 task=base.Team.task
 plan=base.Team.plan
 start=base.Team.start
 complete=base.Team.complete
 judge=base.Team.judge
 def prepare(self,descendant=False):
  sid='old-session';wid='s-'+hashlib.sha256(sid.encode()).hexdigest()[:16]+'-unit'
  root=Path(self.tmp.name)/'sessions';directory=root/'project'/sid;directory.mkdir(parents=True)
  def session(folder,header):
   raw=folder/'header.jsonl';raw.write_text(json.dumps({'type':'session',**header})+'\n');subprocess.run(['zstd','-q','-o',str(folder/'session.v3.jsonl.zstd'),str(raw)],check=True);(folder/'session.lock').touch()
  session(directory,{'id':sid})
  if descendant:
   child=root/'project'/'child';child.mkdir();session(child,{'id':'child','parentSession':sid})
  control=self.repo/'.software-factory/work'/wid;control.mkdir(parents=True);(control/'note.txt').write_text('evidence')
  (self.repo/'.software-factory/owner.json').write_text(json.dumps({'work_id':wid,'created_at':'2000-01-01T00:00:00Z'}))
  return root,directory,wid
 def test_dirty_wip_backed_up_without_reset_or_commit(self):
  root,_,wid=self.prepare();(self.repo/'alpha/value.txt').write_text('unfinished');(self.repo/'new.txt').write_text('unique')
  head=self.git(self.repo,'rev-parse','HEAD');result=r.recover(self.repo,'autorizado por dueño',root)
  self.assertEqual(len(result['closed']),1);self.assertEqual(result['blocked'],[])
  self.assertEqual((self.repo/'alpha/value.txt').read_text(),'unfinished');self.assertEqual((self.repo/'new.txt').read_text(),'unique');self.assertEqual(self.git(self.repo,'rev-parse','HEAD'),head)
  snap=Path(result['closed'][0]['snapshot']);self.assertTrue((snap/'files.tar.gz').exists());self.assertTrue((self.repo/'.software-factory/work'/wid/'note.txt').exists());self.assertFalse((self.repo/'.software-factory/owner.json').exists())
  with tarfile.open(snap/'files.tar.gz') as backup:
   self.assertEqual(backup.extractfile('alpha/value.txt').read(),b'unfinished');self.assertEqual(backup.extractfile('new.txt').read(),b'unique')
  self.assertIn('unfinished',(snap/'working.patch').read_text())
 def test_live_session_and_live_descendant_are_never_closed(self):
  root,directory,_=self.prepare(True)
  for path in (directory/'session.lock',root/'project/child/session.lock'):
   with path.open('r+') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);result=r.recover(self.repo,'autorizado',root)
    self.assertFalse(result['closed']);self.assertTrue(result['blocked']);self.assertTrue((self.repo/'.software-factory/owner.json').exists())
 def test_explicit_runtime_idle_confirmation_can_take_over_a_loaded_session(self):
  root,directory,wid=self.prepare();sid='old-session';lockpath=directory/'session.lock'
  state_dir=t.session_folder(self.repo,sid);state_dir.mkdir(parents=True)
  (state_dir/'state.json').write_text(json.dumps({'version':1,'owner':sid,'main_repo':str(self.repo),'paused':False,'revision':0,'tasks':[{'id':'A','work_id':wid,'status':'working','stage':'implementation'},{'id':'B','work_id':wid+'-integrated','status':'integrated','stage':'integrated'}]}))
  with lockpath.open('r+') as lock:
   fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
   result=r.recover(self.repo,'dueño autorizó recuperar sesión inactiva',root,actor='new-session',verified_idle_sessions=[sid])
  self.assertEqual(len(result['closed']),1);self.assertFalse((self.repo/'.software-factory/owner.json').exists())
  recovered=t.read(self.repo,sid)
  self.assertTrue(recovered['paused']);self.assertEqual(recovered['tasks'][0]['status'],'interrupted')
  self.assertEqual(recovered['tasks'][1]['status'],'integrated')
 def test_unknown_owner_or_failed_backup_preserves_reservation(self):
  root,_,_=self.prepare()
  with patch.object(r,'snapshot',side_effect=t.TeamError('fallo de respaldo')):
   result=r.recover(self.repo,'autorizado',root);self.assertFalse(result['closed'])
  self.assertTrue((self.repo/'.software-factory/owner.json').exists())
  with patch.object(r,'session_headers',return_value={}):self.assertTrue(r.recover(self.repo,'autorizado',root)['blocked'])
 def test_active_process_and_missing_authorization_block(self):
  root,_,_=self.prepare()
  with self.assertRaises(t.TeamError):r.recover(self.repo,'',root)
  with patch.object(r,'active_cwd',return_value=123):self.assertTrue(r.recover(self.repo,'autorizado',root)['blocked'])
 def test_active_evaluation_and_managed_team_preserve_owner(self):
  root,_,wid=self.prepare()
  with patch.object(f,'_evaluation_active',return_value=True):self.assertTrue(r.recover(self.repo,'autorizado',root)['blocked'])
  directory=t.folder(self.repo);directory.mkdir(parents=True,exist_ok=True)
  (directory/'state.json').write_text(json.dumps({'version':1,'tasks':[{'work_id':wid}]}))
  result=r.recover(self.repo,'autorizado',root)
  self.assertIn('equipo actual',result['blocked'][0]['reason']);self.assertTrue((self.repo/'.software-factory/owner.json').exists())
 def test_corrupt_or_duplicate_session_identity_fails_closed(self):
  root,directory,_=self.prepare()
  bad=root/'project/bad';bad.mkdir();(bad/'session.v3.jsonl.zstd').write_bytes(b'corrupt')
  with self.assertRaisesRegex(t.TeamError,'ilegible'):r.recover(self.repo,'autorizado',root)
  (bad/'session.v3.jsonl.zstd').write_bytes((directory/'session.v3.jsonl.zstd').read_bytes())
  with self.assertRaisesRegex(t.TeamError,'duplicada'):r.recover(self.repo,'autorizado',root)
  self.assertTrue((self.repo/'.software-factory/owner.json').exists())
 def test_unrelated_untracked_files_do_not_prevent_integration(self):
  self.plan(self.task('A','alpha/value.txt'));a=self.start('A');self.complete(a)
  (self.repo/'personal.txt').write_text('conservar')
  t.integration(self.repo,self.actor,'A');t.integration(self.repo,self.actor,'A',True)
  self.assertEqual((self.repo/'personal.txt').read_text(),'conservar');self.assertEqual(t.status(self.repo)['counts']['integrated'],1)
 def test_untracked_collision_is_not_overwritten_by_integration(self):
  self.plan(self.task('A','alpha/new.txt'));a=self.start('A')
  checkout=Path(a['repo']);(checkout/'alpha/new.txt').write_text('before\n');self.git(checkout,'add','.');self.git(checkout,'commit','-qm','prepare target')
  # Validation is simulated here to isolate Git's overwrite protection.
  directory=t.state_folder(self.repo,self.actor);state=t.read(self.repo);state['tasks'][0].update(status='ready',activation_settled=True);(directory/'state.json').write_text(json.dumps(state))
  (self.repo/'alpha/new.txt').write_text('foreign work')
  head=self.git(self.repo,'rev-parse','HEAD')
  with patch.object(t,'verify_ready',return_value=self.git(checkout,'rev-parse','HEAD')):
   t.integration(self.repo,self.actor,'A')
   with self.assertRaises(t.TeamError):t.integration(self.repo,self.actor,'A',True)
  self.assertEqual((self.repo/'alpha/new.txt').read_text(),'foreign work');self.assertEqual(self.git(self.repo,'rev-parse','HEAD'),head)
  self.assertEqual(t.read(self.repo)['tasks'][0]['status'],'integrating')
 def test_v4_only_owner_session_is_recovered(self):
  # Defecto del 2026-12-06 (P371): la sesión dueña se guardaba como v4 y el
  # escaneo sólo miraba v3; su reserva quedaba huérfana para siempre.
  sid='v4-owner';wid='s-'+hashlib.sha256(sid.encode()).hexdigest()[:16]+'-unit'
  root=Path(self.tmp.name)/'sessions';directory=root/'project'/sid;directory.mkdir(parents=True)
  raw=directory/'header.jsonl';raw.write_text(json.dumps({'type':'session','id':sid})+'\n')
  subprocess.run(['zstd','-q','-o',str(directory/'session.v4.jsonl.zstd'),str(raw)],check=True);(directory/'session.lock').touch()
  control=self.repo/'.software-factory/work'/wid;control.mkdir(parents=True);(control/'note.txt').write_text('evidence')
  (self.repo/'.software-factory/owner.json').write_text(json.dumps({'work_id':wid,'created_at':'2000-01-01T00:00:00Z'}))
  result=r.recover(self.repo,'autorizado por dueño',root)
  self.assertEqual(len(result['closed']),1);self.assertEqual(result['blocked'],[])
  self.assertFalse((self.repo/'.software-factory/owner.json').exists())
  self.assertTrue((self.repo/'.software-factory/work'/wid/'note.txt').exists())
 def test_migrated_directory_with_v3_and_v4_counts_once(self):
  # La migración conserva v3 junto a v4 en el mismo directorio: una cabecera
  # por directorio, identidad idéntica entre formatos.
  sid='mixed-session'
  root=Path(self.tmp.name)/'sessions';directory=root/'project'/sid;directory.mkdir(parents=True)
  raw=directory/'header.jsonl';raw.write_text(json.dumps({'type':'session','id':sid})+'\n')
  subprocess.run(['zstd','-q','-o',str(directory/'session.v3.jsonl.zstd'),str(raw)],check=True)
  subprocess.run(['zstd','-q','-o',str(directory/'session.v4.jsonl.zstd'),str(raw)],check=True)
  (directory/'session.lock').touch()
  self.assertEqual(list(r.session_headers(root)),[sid])
