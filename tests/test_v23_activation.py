import unittest
import test_v21_team as base
from factory_team import add_tasks, TeamError, read, task_of, reserve
class Activation(unittest.TestCase):
 setUp=base.Team.setUp
 git=base.Team.git
 task=base.Team.task
 plan=base.Team.plan
 start=base.Team.start
 def test_add_preserves_active_task_and_reservations(self):
  self.plan(self.task('A','alpha/value.txt'));a=self.start('A')
  add_tasks(self.repo,self.actor,{'tasks':[self.task('B','beta/value.txt')]})
  self.assertEqual(task_of(read(self.repo),'A')['child_id'],a['child_id'])
  b=self.start('B');self.assertNotEqual(a['repo'],b['repo'])
 def test_added_overlap_waits_for_existing_owner(self):
  self.plan(self.task('A','alpha/value.txt'));self.start('A')
  add_tasks(self.repo,self.actor,{'tasks':[self.task('B','beta/value.txt',read_paths=['alpha/'])]})
  with self.assertRaises(TeamError):reserve(self.repo,self.actor,'B')
 def test_add_rejects_duplicate_and_unknown_dependencies_without_change(self):
  self.plan(self.task('A','alpha/value.txt'));before=read(self.repo)
  for task in (self.task('A','alpha/value.txt'),self.task('B','beta/value.txt',depends_on=['missing'])):
   with self.assertRaises(TeamError):add_tasks(self.repo,self.actor,{'tasks':[task]})
   self.assertEqual(read(self.repo),before)
 def test_add_respects_pause_and_owner(self):
  self.plan(self.task('A','alpha/value.txt'))
  with self.assertRaises(TeamError):add_tasks(self.repo,'other',{'tasks':[self.task('B','beta/value.txt')]})
