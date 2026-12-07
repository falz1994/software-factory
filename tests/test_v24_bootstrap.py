import unittest
from pathlib import Path
import test_v21_team as base
import factory_team as t
class Bootstrap(unittest.TestCase):
 setUp=base.Team.setUp
 git=base.Team.git
 task=base.Team.task
 plan=base.Team.plan
 start=base.Team.start
 def test_duplicate_canonical_docs_fail_before_any_worker(self):
  a=self.task('A','alpha/value.txt');b=self.task('B','beta/value.txt')
  for task in (a,b):task['write_paths'].append('specs/backlog.md')
  with self.assertRaisesRegex(t.TeamError,'integration_paths'):self.plan(a,b)
  self.assertIsNone(t.read(self.repo))
 def test_documents_are_parent_only_until_integration(self):
  a=self.task('A','alpha/value.txt',integration_paths=['specs/backlog.md']);b=self.task('B','beta/value.txt',integration_paths=['specs/backlog.md'])
  self.plan(a,b);a=self.start('A');self.start('B');repo=Path(a['repo']);(repo/'specs').mkdir();(repo/'specs/backlog.md').write_text('entrega')
  with self.assertRaisesRegex(t.TeamError,'fuera de la reserva'):t.audit_paths(t.task_of(t.read(self.repo),'A'))
  a['status']='integrating';t.audit_paths(a)
 def test_inspection_never_reclaims_or_uses_age(self):
  p=self.repo/'.software-factory/owner.json';p.parent.mkdir();p.write_text('{"work_id":"external","created_at":"2000-01-01T00:00:00Z"}')
  report=t.inspect_reservations(self.repo);self.assertTrue(p.exists());self.assertTrue(report['reservations']);self.assertIn('no demuestra',report['reservations'][0]['recommendation'])
 def test_integration_path_cannot_hide_code_or_agent_rules(self):
  for path in ('backend/src/index.ts','AGENTS.md'):
   with self.assertRaises(t.TeamError):self.plan(self.task('A','alpha/value.txt',integration_paths=[path]))

 def test_selective_close_preserves_evidence_and_rejects_dirty_target(self):
  import factory as f,json
  folder=self.repo/'.software-factory/work/legacy';folder.mkdir(parents=True)
  (folder/'contract.json').write_text(json.dumps(self.task('A','alpha/value.txt')['contract']))
  token=f.WORK_ID.set('legacy')
  try:f.ensure_owner(self.repo,True);f.seal_scope(self.repo)
  finally:f.WORK_ID.reset(token)
  (self.repo/'alpha/value.txt').write_text('unfinished')
  with self.assertRaisesRegex(t.TeamError,'sin commit'):t.close_reservation(self.repo,self.repo,'legacy','cierre autorizado')
  (self.repo/'alpha/value.txt').write_text('before\n')
  result=t.close_reservation(self.repo,self.repo,'legacy','propietario detenido y cierre autorizado')
  self.assertTrue(result['evidence_preserved']);self.assertTrue((folder/'scope.json').exists());self.assertFalse((self.repo/'.software-factory/owner.json').exists())
