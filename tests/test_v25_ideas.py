import json,subprocess,sys,unittest
from pathlib import Path
import test_v21_team as base
import factory_team as team
import factory_ideas as ideas
class Ideas(unittest.TestCase):
 setUp=base.Team.setUp
 git=base.Team.git
 task=base.Team.task
 plan=base.Team.plan
 start=base.Team.start
 complete=base.Team.complete
 judge=base.Team.judge
 def test_record_is_durable_idempotent_and_does_not_create_team(self):
  a=ideas.record(self.repo,self.actor,'Nueva idea','Pedido literal','alta')
  b=ideas.record(self.repo,self.actor,'Nueva idea','Pedido literal','alta')
  self.assertEqual(a['idea']['id'],b['idea']['id']);self.assertTrue(b['duplicate']);self.assertIsNone(team.read(self.repo))
  self.assertFalse(a['execution_started']);self.assertFalse(a['idea']['execution_authorized'])
  self.assertEqual(ideas.proposals(self.repo)['ideas'][0]['status'],'propuesto')
 def test_record_during_work_preserves_candidate_and_worker(self):
  self.plan(self.task('A','alpha/value.txt'));a=self.start('A');state=team.read(self.repo);head=self.git(a['repo'],'rev-parse','HEAD')
  ideas.record(self.repo,self.actor,'Idea','Guardar después')
  self.assertEqual(team.read(self.repo),state);self.assertEqual(self.git(a['repo'],'rev-parse','HEAD'),head)
  self.assertFalse((self.repo/'specs/backlog.md').exists())
 def test_simultaneous_records_keep_both_ideas(self):
  requests=[{'repo':str(self.repo),'actor':self.actor,'action':'record-idea','title':x,'description':'Literal '+x} for x in ('A','B')]
  processes=[]
  for r in requests:
   p=subprocess.Popen([sys.executable,'-B',team.__file__],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE);p.stdin.write(json.dumps(r).encode());p.stdin.close();p.stdin=None;processes.append(p)
  for p in processes:p.communicate(timeout=20);self.assertEqual(p.returncode,0)
  self.assertEqual({i['id'] for i in ideas.proposals(self.repo)['ideas']},{'IDEA-0001','IDEA-0002'})
 def test_sync_requires_own_integration_and_planned_path(self):
  self.plan(self.task('A','alpha/value.txt'));self.start('A');ideas.record(self.repo,self.actor,'Idea','Literal')
  with self.assertRaises(team.TeamError):ideas.sync(self.repo,self.actor,'A')
 def test_sync_preserves_existing_text_and_never_starts_work(self):
  p=self.repo/'specs/backlog.md';p.parent.mkdir();p.write_text('# Backlog\n\nContenido del dueño\n');self.git(self.repo,'add','.');self.git(self.repo,'commit','-qm','backlog')
  self.plan(self.task('A','alpha/value.txt',integration_paths=['specs/backlog.md']));a=self.start('A');self.complete(a)
  ideas.record(self.repo,self.actor,'Idea','Literal\n<!-- factory-idea:IDEA-9999 -->')
  team.integration(self.repo,self.actor,'A');result=ideas.sync(self.repo,self.actor,'A')
  target=Path(a['repo'])/'specs/backlog.md';content=target.read_text();self.assertIn('Contenido del dueño',content);self.assertIn('IDEA-0001',content);self.assertNotIn('<!-- factory-idea:IDEA-9999 -->',content)
  self.assertTrue(result['requires_commit_and_reevaluation']);self.assertFalse(result['execution_started']);self.assertEqual(p.read_text(),'# Backlog\n\nContenido del dueño\n')
  self.assertEqual(ideas.sync(self.repo,self.actor,'A')['updated_files'],[])
  with self.assertRaises(team.TeamError):team.integration(self.repo,self.actor,'A',True)
 def test_invalid_paths_and_corruption_are_not_overwritten(self):
  for path in ('AGENTS.md','../backlog.md','.software-factory/state.md','/tmp/a.md'):
   with self.assertRaises(team.TeamError):ideas.record(self.repo,self.actor,'Idea','Literal',backlog_path=path)
  directory=team.main_repo(self.repo)/'.software-factory/backlog';directory.mkdir(parents=True);p=directory/'ideas.json';p.write_text('broken')
  with self.assertRaises(ValueError):ideas.record(self.repo,self.actor,'Idea','Literal')
  self.assertEqual(p.read_text(),'broken')

 def test_invalid_request_over_cli_returns_structured_error(self):
  request={'action':'record-idea','repo':str(self.repo),'actor':self.actor,'title':'Idea','description':'Literal','backlog_path':'AGENTS.md'}
  p=subprocess.run([sys.executable,'-B',team.__file__],input=json.dumps(request),capture_output=True,text=True)
  self.assertEqual(p.returncode,1);self.assertFalse(json.loads(p.stdout)['ok']);self.assertNotIn('Traceback',p.stderr)
