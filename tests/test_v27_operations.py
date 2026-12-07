"""Real Git/locks and simulated judgments, covering the pilot's runtime failures."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import test_v21_team as base
import factory as f
import factory_team as t
import factory_verification as v

class Operations(unittest.TestCase):
    setUp=base.Team.setUp
    git=base.Team.git
    task=base.Team.task
    plan=base.Team.plan
    start=base.Team.start
    complete=base.Team.complete
    judge=base.Team.judge

    def test_team_state_is_scoped_to_the_owning_session(self):
        first=self.task('A','alpha/value.txt');second=self.task('B','beta/value.txt')
        self.plan(first)
        t.create_plan(self.repo,'another-root-session',{'tasks':[second]})
        self.assertEqual(t.status(self.repo,self.actor)['owner'],self.actor)
        self.assertEqual(t.status(self.repo,'another-root-session')['owner'],'another-root-session')
        self.assertEqual([x['id'] for x in t.status(self.repo,self.actor)['tasks']],['A'])
        self.assertEqual([x['id'] for x in t.status(self.repo,'another-root-session')['tasks']],['B'])
        self.assertEqual(t.status(self.repo),{'configured':False},"Unqualified status must not leak a team's state across sessions.")
        self.assertEqual(len(t.all_states(self.repo)),2)
        (t.folder(self.repo)/'verification.json').write_text(json.dumps({'version':1,'active':{'work_id':'foreign-work'},'waiting':[{'work_id':'foreign-wait'}]}))
        isolated=t.status(self.repo,self.actor)['verification']
        self.assertIsNone(isolated['active']['work_id']);self.assertEqual(isolated['waiting'],[])

    def test_waiter_gets_next_verification_turn_without_leapfrogging(self):
        self.plan(self.task('A','alpha/value.txt'),self.task('B','beta/value.txt'))
        a=self.start('A');b=self.start('B')
        with t.stage_slot(Path(a['repo']),a['work_id']):
            with self.assertRaisesRegex(t.TeamError,'Otra verificación'):
                with t.stage_slot(Path(b['repo']),b['work_id']):self.fail('busy')
            self.assertEqual(v.snapshot(self.repo)['active']['work_id'],a['work_id'])
        self.assertIsNone(v.snapshot(self.repo)['active'])
        with self.assertRaisesRegex(t.TeamError,'FIFO'):
            with t.stage_slot(Path(a['repo']),a['work_id']):self.fail('leapfrog')
        with t.stage_slot(Path(b['repo']),b['work_id']):pass
        with t.stage_slot(Path(a['repo']),a['work_id']):pass
        self.assertEqual(v.snapshot(self.repo)['waiting'],[])

    def test_verification_exception_releases_slot_and_paused_worker_cannot_use_it(self):
        self.plan(self.task('A','alpha/value.txt'));a=self.start('A')
        with self.assertRaisesRegex(RuntimeError,'failure'):
            with t.stage_slot(Path(a['repo']),a['work_id']):raise RuntimeError('failure')
        self.assertIsNone(v.snapshot(self.repo)['active'])
        t.pause(self.repo,self.actor,True,'parar')
        with self.assertRaises(t.TeamError):
            with t.stage_slot(Path(a['repo']),a['work_id']):pass

    def test_interruption_cancels_wait_ticket_without_releasing_work_reservation(self):
        self.plan(self.task('A','alpha/value.txt'),self.task('B','beta/value.txt'))
        a=self.start('A');b=self.start('B')
        with t.stage_slot(Path(a['repo']),a['work_id']):
            with self.assertRaises(t.TeamError):
                with t.stage_slot(Path(b['repo']),b['work_id']):pass
        t.update(self.repo,self.actor,'B','interrupted','parada explícita')
        self.assertEqual(v.snapshot(self.repo)['waiting'],[])
        self.assertTrue((Path(b['repo'])/'.software-factory/owner.json').exists())

    def test_parent_merges_recorded_base_and_same_child_reevaluates(self):
        self.plan(self.task('A','alpha/value.txt'),self.task('B','beta/value.txt'))
        a=self.start('A');b=self.start('B');self.complete(a);self.complete(b)
        t.integration(self.repo,self.actor,'A');t.integration(self.repo,self.actor,'A',True)
        before=self.git(self.repo,'rev-parse','HEAD')
        t.integration(self.repo,self.actor,'B');t.merge_integration_base(self.repo,self.actor,'B')
        self.assertEqual(self.git(self.repo,'rev-parse','HEAD'),before)
        resumed=t.resume_task(self.repo,self.actor,'B');self.assertEqual(resumed['status'],'integrating');self.assertEqual(resumed['child_id'],b['child_id'])
        token=f.WORK_ID.set(b['work_id'])
        try:
            with patch.object(f,'call_judge',side_effect=self.judge),patch.dict('os.environ',{'FACTORY_SPLIT_JUDGES':'1'}),contextlib.redirect_stdout(io.StringIO()):self.assertEqual(f.evaluate(Path(b['repo']),True),0)
        finally:f.WORK_ID.reset(token)
        t.update(self.repo,self.actor,'B','ready','reevaluado',child=b['child_id'])
        self.assertEqual(t.read(self.repo)['integration']['task'],'B')
        with self.assertRaisesRegex(t.TeamError,'activo'):t.integration(self.repo,self.actor,'B',True)
        t.settled(self.repo,self.actor,b['child_id'],'completed');t.integration(self.repo,self.actor,'B',True)
        self.assertEqual(t.read(self.repo)['tasks'][1]['status'],'integrated')

    def test_merge_requires_own_turn_and_idle_child(self):
        self.plan(self.task('A','alpha/value.txt'));a=self.start('A');self.complete(a)
        with self.assertRaises(t.TeamError):t.merge_integration_base(self.repo,self.actor,'A')
        t.integration(self.repo,self.actor,'A')
        with self.assertRaises(t.TeamError):t.merge_integration_base(self.repo,'other-owner','A')
        t.resume_task(self.repo,self.actor,'A')
        with self.assertRaisesRegex(t.TeamError,'fin'):t.merge_integration_base(self.repo,self.actor,'A')

    def test_sync_target_fast_forward_preserves_untracked_and_rejects_divergence(self):
        remote=Path(self.tmp.name)/'remote.git';other=Path(self.tmp.name)/'other'
        self.git(self.repo,'init','--bare',str(remote));self.git(self.repo,'remote','add','origin',str(remote));self.git(self.repo,'push','-u','origin','main')
        self.git(self.repo,'clone','-b','main',str(remote),str(other));self.git(other,'config','user.name','Test');self.git(other,'config','user.email','test@example.invalid')
        (other/'remote.txt').write_text('remote');self.git(other,'add','.');self.git(other,'commit','-qm','remote');self.git(other,'push')
        (self.repo/'personal.txt').write_text('conservar')
        result=t.sync_target(self.repo,self.actor,'sincronización autorizada')
        self.assertEqual(result['head'],self.git(other,'rev-parse','HEAD'));self.assertEqual((self.repo/'personal.txt').read_text(),'conservar')
        (other/'other.txt').write_text('remote');self.git(other,'add','.');self.git(other,'commit','-qm','remote 2');self.git(other,'push')
        (self.repo/'local.txt').write_text('local');self.git(self.repo,'add','local.txt');self.git(self.repo,'commit','-qm','local')
        before=self.git(self.repo,'rev-parse','HEAD')
        with self.assertRaises(t.TeamError):t.sync_target(self.repo,self.actor,'sincronizar')
        self.assertEqual(self.git(self.repo,'rev-parse','HEAD'),before)
