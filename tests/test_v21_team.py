"""Real Git worktrees and persistent coordination; LLM judgments are simulated."""
import contextlib
import copy
import fcntl
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import factory as f
import factory_team as team

class Team(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.repo=Path(self.tmp.name)/'project ñ';self.repo.mkdir();self.actor='parent-session'
        self.git(self.repo,'init','-qb','main');self.git(self.repo,'config','user.name','Test');self.git(self.repo,'config','user.email','test@example.invalid')
        (self.repo/'.gitignore').write_text('.software-factory/\n.cache/\ne2e/node_modules/\n')
        for name in ('alpha','beta','gamma'):
            (self.repo/name).mkdir();(self.repo/name/'value.txt').write_text('before\n')
        self.git(self.repo,'add','.');self.git(self.repo,'commit','-qm','base')
    def git(self,repo,*args):return subprocess.check_output(['git','-C',str(repo),*args],stderr=subprocess.STDOUT).decode().strip()
    def task(self,ident,path,**updates):
        contract={'version':1,'planning_version':20,'delivery_id':'delivery-'+ident,'request':'Mejorar '+ident,'objective':'Resultado '+ident,'preservation_mode':'required','baseline_setup_paths':[],'baseline_setup_reasons':{},'tasks':[{'id':ident,'criteria':[{'id':'C1','text':'Se añade after conservando before','evidence_tests':[0]}],'tests':[['grep','after',path]],'review_profile':'focused','risk_level':'standard','risk_reason':'Cambio acotado','preservation':[{'behavior':'before sigue presente','argv':['grep','before',path],'kind':'assertion','assertion_reason':'Comprueba directamente el contenido'}]}]}
        return {'id':ident,'title':'Resultado '+ident,'analysis':'Inspeccionados llamadores y recursos de '+ident,'write_paths':[path],'read_paths':[],'resources':[{'name':'domain:'+ident,'mode':'write'}],'depends_on':[],'contract':contract,**updates}
    def plan(self,*tasks):return team.create_plan(self.repo,self.actor,{'tasks':list(tasks)})
    def start(self,ident):
        t=team.reserve(self.repo,self.actor,ident)
        team.bind(self.repo,self.actor,ident,'child-'+ident,t['token'])
        return team.task_of(team.read(self.repo),ident)
    def test_independent_tasks_start_with_separate_identity_and_dependencies(self):
        (self.repo/'.cache').mkdir();(self.repo/'e2e/node_modules').mkdir(parents=True)
        self.plan(self.task('A','alpha/value.txt'),self.task('B','beta/value.txt'))
        a=self.start('A');b=self.start('B')
        self.assertNotEqual(a['repo'],b['repo']);self.assertNotEqual(a['work_id'],b['work_id'])
        self.assertFalse((Path(a['repo'])/'.cache').exists());self.assertFalse((Path(a['repo'])/'e2e/node_modules').exists())
        self.assertEqual(team.status(self.repo)['occupied_slots'],2)
    def test_write_read_overlap_blocks_even_in_different_branches(self):
        self.plan(self.task('A','alpha/value.txt'),self.task('B','beta/value.txt',read_paths=['alpha/']))
        self.start('A')
        with self.assertRaisesRegex(team.TeamError,'dependencia|archivo'):self.start('B')
    def test_shared_resource_blocks_without_overlapping_paths(self):
        resource=[{'name':'db:catalog','mode':'write'}]
        self.plan(self.task('A','alpha/value.txt',resources=resource),self.task('B','beta/value.txt',resources=resource));self.start('A')
        with self.assertRaisesRegex(team.TeamError,'recurso'):self.start('B')
    def test_read_only_resource_sharing_and_two_worker_cap(self):
        shared=[{'name':'api:catalog','mode':'read'}]
        self.plan(*(self.task(i,p+'/value.txt',resources=shared) for i,p in zip('ABC',('alpha','beta','gamma'))));self.start('A');self.start('B')
        with self.assertRaisesRegex(team.TeamError,'límite'):self.start('C')
    def test_dependencies_wait_for_integration_and_cycles_are_rejected(self):
        a=self.task('A','alpha/value.txt');b=self.task('B','beta/value.txt',depends_on=['A'])
        self.plan(a,b)
        with self.assertRaisesRegex(team.TeamError,'depende'):self.start('B')
        a['depends_on']=['B']
        with self.assertRaisesRegex(team.TeamError,'circular'):team.create_plan(self.repo,self.actor,{'tasks':[a,b]})
    def test_other_session_cannot_take_over_or_release_by_age(self):
        self.plan(self.task('A','alpha/value.txt'));self.start('A')
        with self.assertRaisesRegex(team.TeamError,'otra sesión|aislado'):team.pause(self.repo,'intruder',True,'take over')
        self.assertEqual(team.status(self.repo)['occupied_slots'],1)
    def test_dev_commands_must_be_invocable_as_declared(self):
        # Formas que el guard nunca puede ejecutar tal como se declaran mueren en el
        # plan, no en un ciclo bloqueado→amend→resume (P363, 2026-12-05).
        with self.assertRaisesRegex(team.TeamError,'cd como tokens propios'):
            self.plan(self.task('A','alpha/value.txt',dev_commands=[['bash','-c','cd','backend','&&','npm','ci']]))
        with self.assertRaisesRegex(team.TeamError,'ejecutable tal cual'):
            self.plan(self.task('A','alpha/value.txt',dev_commands=[['bash','-c','cd','backend','&&','npm ci']]))
        with self.assertRaisesRegex(team.TeamError,'ejecutable tal cual'):
            self.plan(self.task('A','alpha/value.txt',dev_commands=[['npm ci --prefix backend']]))
        self.plan(self.task('A','alpha/value.txt',dev_commands=[['bash','-c','cd backend && npx prisma generate'],['npm','ci','--prefix','backend']]))
    def test_external_reservation_prevents_starting_blind(self):
        path=self.repo/'.software-factory/owner.json';path.parent.mkdir();path.write_text(json.dumps({'work_id':'other-session'}))
        with self.assertRaisesRegex(team.TeamError,'activos sin manifiesto'):self.plan(self.task('A','alpha/value.txt'))
        self.assertTrue(path.exists())
    def test_pause_keeps_reservations_and_recovery_is_persistent(self):
        self.plan(self.task('A','alpha/value.txt'));t=self.start('A');team.pause(self.repo,self.actor,True,'usuario pide parar')
        with self.assertRaisesRegex(team.TeamError,'pausado'):
            with team.stage_slot(Path(t['repo']),t['work_id']):pass
        self.assertEqual(team.status(self.repo)['occupied_slots'],1)
        team.pause(self.repo,self.actor,False,'continuar');self.assertEqual(team.read(self.repo)['tasks'][0]['child_id'],'child-A')
    def test_scope_expansion_preserves_block_and_requires_new_conflict_check(self):
        self.plan(self.task('A','alpha/value.txt'),self.task('B','beta/value.txt'));a=self.start('A');self.start('B')
        team.update(self.repo,self.actor,'A','blocked','necesita ampliar',child='child-A')
        with self.assertRaisesRegex(team.TeamError,'archivo|dependencia'):team.amend(self.repo,self.actor,'A',{'write_paths':['alpha/value.txt','beta/']},'alcance revisado')
    def test_amend_rejects_preservation_plan_change_over_passed_baseline(self):
        # Lección del 2026-12-05 (P363): el amend parcheaba el plan de la copia de
        # control dejando el archivo inmutable con el plan viejo; preflight abortaba
        # con «historial distinto». La regla ahora es abrir unidad nueva.
        self.plan(self.task('A','alpha/value.txt'));a=self.start('A')
        repo=Path(a['repo']);token=f.WORK_ID.set(a['work_id'])
        try:f.ensure_owner(repo);f.seal_scope(repo)
        finally:f.WORK_ID.reset(token)
        base=repo/'.software-factory'/'work'/a['work_id']/'baseline.json'
        base.write_text(json.dumps({'status':'passed','plan':f.preservation_plan(a['contract'])}))
        team.update(self.repo,self.actor,'A','blocked','solicitud del dueño',child='child-A')
        contract=copy.deepcopy(a['contract']);contract['tasks'][0]['preservation'][0]['behavior']='before sigue presente (revisado)'
        with self.assertRaisesRegex(team.TeamError,'baseline'):
            team.amend(self.repo,self.actor,'A',{'contract':contract},'revisión del plan')
        self.assertEqual(team.task_of(team.read(self.repo),'A')['contract']['tasks'][0]['preservation'][0]['behavior'],'before sigue presente')
    def test_amend_allows_preservation_change_without_passed_baseline(self):
        self.plan(self.task('A','alpha/value.txt'));a=self.start('A')
        repo=Path(a['repo']);token=f.WORK_ID.set(a['work_id'])
        try:f.ensure_owner(repo);f.seal_scope(repo)
        finally:f.WORK_ID.reset(token)
        base=repo/'.software-factory'/'work'/a['work_id']/'baseline.json'
        base.write_text(json.dumps({'status':'failed','plan':f.preservation_plan(a['contract'])}))
        team.update(self.repo,self.actor,'A','blocked','solicitud del dueño',child='child-A')
        contract=copy.deepcopy(a['contract']);contract['tasks'][0]['preservation'][0]['behavior']='before sigue presente (revisado)'
        team.amend(self.repo,self.actor,'A',{'contract':contract},'revisión del plan')
        self.assertEqual(json.loads(base.read_text())['plan'],f.preservation_plan(contract))
        self.assertEqual(team.task_of(team.read(self.repo),'A')['status'],'blocked')
    def test_out_of_scope_changes_cannot_run_tests_or_be_ready_but_can_report_block(self):
        self.plan(self.task('A','alpha/value.txt'));a=self.start('A');(Path(a['repo'])/'beta/value.txt').write_text('changed')
        with self.assertRaisesRegex(team.TeamError,'fuera de la reserva'):
            with team.stage_slot(Path(a['repo']),a['work_id']):self.fail('No debe ejecutar pruebas')
        team.update(self.repo,self.actor,'A','blocked','desvío detectado',child='child-A')
        self.assertIn('fuera de la reserva',team.read(self.repo)['tasks'][0]['note'])
    def test_verification_slot_is_global_and_released_on_failure(self):
        self.plan(self.task('A','alpha/value.txt'),self.task('B','beta/value.txt'));a=self.start('A');b=self.start('B')
        with team.stage_slot(Path(a['repo']),a['work_id']):
            with self.assertRaisesRegex(team.TeamError,'Otra verificación'):
                with team.stage_slot(Path(b['repo']),b['work_id']):pass
        with team.stage_slot(Path(b['repo']),b['work_id']):pass
    def test_wrong_child_and_duplicate_dispatch_are_rejected(self):
        self.plan(self.task('A','alpha/value.txt'));a=self.start('A')
        with self.assertRaises(team.TeamError):team.reserve(self.repo,self.actor,'A')
        with self.assertRaises(team.TeamError):team.update(self.repo,self.actor,'A','tests','',child='wrong')
        with self.assertRaises(team.TeamError):team.bind(self.repo,self.actor,'A','wrong',a['token'])
    def judge(self,role,task,*args):
        return {'role':role,'provider':f.PROVIDER,'endpoint':f.ENDPOINT,'requested_model':f.MODEL,'reported_model':f.MODEL,'billing_source':'go','usage':{'opencode':{'billing_source':'go'},'prompt_tokens':1,'completion_tokens':1},'errors':[],'verdict':{'verdict':'pass','blocking':[],'checks':[{'id':c['id'],'status':'pass','evidence':'ejecución de prueba'} for c in f.role_criteria(task,role)]}}
    def complete(self,t,settle=True):
        repo=Path(t['repo']);token=f.WORK_ID.set(t['work_id'])
        try:
            f.seal_scope(repo)
            with contextlib.redirect_stdout(io.StringIO()):self.assertEqual(f.baseline_cmd(repo),0)
            path=repo/t['write_paths'][0];path.write_text('before after\n');self.git(repo,'add','.');self.git(repo,'commit','-qm',t['id'])
            with patch.object(f,'call_judge',side_effect=self.judge),patch.dict('os.environ',{'FACTORY_SPLIT_JUDGES':'1'}),contextlib.redirect_stdout(io.StringIO()):self.assertEqual(f.evaluate(repo,True),0)
        finally:f.WORK_ID.reset(token)
        team.update(self.repo,self.actor,t['id'],'ready','validado',child=t['child_id'])
        if settle:team.settled(self.repo,self.actor,t['child_id'],'completed')
    def test_local_integration_serializes_and_requires_approval_after_new_base(self):
        self.plan(self.task('A','alpha/value.txt'),self.task('B','beta/value.txt'));a=self.start('A');b=self.start('B');self.complete(a);self.complete(b)
        team.integration(self.repo,self.actor,'A')
        with self.assertRaisesRegex(team.TeamError,'ocupada'):team.integration(self.repo,self.actor,'B')
        team.integration(self.repo,self.actor,'A',True)
        lease=team.integration(self.repo,self.actor,'B')
        with self.assertRaises(team.TeamError):team.integration(self.repo,self.actor,'B',True)
        self.git(b['repo'],'rebase',lease['target_head'])
        with self.assertRaisesRegex(team.TeamError,'aprobación'):team.integration(self.repo,self.actor,'B',True)
        token=f.WORK_ID.set(b['work_id'])
        try:
            with patch.object(f,'call_judge',side_effect=self.judge),patch.dict('os.environ',{'FACTORY_SPLIT_JUDGES':'1'}),contextlib.redirect_stdout(io.StringIO()):self.assertEqual(f.evaluate(Path(b['repo']),True),0)
        finally:f.WORK_ID.reset(token)
        current=team.task_of(team.read(self.repo),'B');report=json.loads((Path(b['repo'])/'.software-factory/work'/b['work_id']/'report.json').read_text())
        self.assertEqual(report['review_base_head'],lease['target_head'])
        changes=(Path(b['repo'])/'.software-factory/work'/b['work_id']/'runs'/report['run_id']/'changes.txt').read_text()
        self.assertNotIn('alpha/value.txt',changes,'La revisión propia no atribuye al ejecutor los cambios ya integrados de A')
        team.integration(self.repo,self.actor,'B',True)
        self.assertEqual((self.repo/'alpha/value.txt').read_text(),'before after\n');self.assertEqual((self.repo/'beta/value.txt').read_text(),'before after\n')
        team.close_team(self.repo,self.actor);self.assertTrue(team.read(self.repo)['closed'])
        self.assertFalse((Path(a['repo'])/'.software-factory/owner.json').exists())
    def test_dirty_target_and_unapproved_ready_are_not_integrated(self):
        self.plan(self.task('A','alpha/value.txt'));a=self.start('A')
        with self.assertRaises(team.TeamError):team.update(self.repo,self.actor,'A','ready','',child=a['child_id'])
        self.complete(a);(self.repo/'gamma/value.txt').write_text('foreign work')
        with self.assertRaisesRegex(team.TeamError,'cambios'):team.integration(self.repo,self.actor,'A')
        self.assertEqual((self.repo/'gamma/value.txt').read_text(),'foreign work')

    def test_ready_retains_execution_slot_until_native_settlement(self):
        self.plan(self.task('A','alpha/value.txt'));a=self.start('A');self.complete(a,settle=False)
        self.assertEqual(team.status(self.repo)['occupied_slots'],1)
        with self.assertRaisesRegex(team.TeamError,'fin de activación'):team.integration(self.repo,self.actor,'A')
        team.settled(self.repo,self.actor,a['child_id'],'completed')
        self.assertEqual(team.status(self.repo)['occupied_slots'],0);team.integration(self.repo,self.actor,'A')
    def test_contract_revision_records_history_and_preserves_delivery_identity(self):
        self.plan(self.task('A','alpha/value.txt'));a=self.start('A');token=f.WORK_ID.set(a['work_id'])
        try:f.seal_scope(Path(a['repo']))
        finally:f.WORK_ID.reset(token)
        team.update(self.repo,self.actor,'A','blocked','criterio por aclarar',child=a['child_id'])
        revised=copy.deepcopy(a['contract']);revised['tasks'][0]['criteria'][0]['text']='Se conserva before y se añade after según aclaración'
        team.amend(self.repo,self.actor,'A',{'contract':revised},'aclaración autorizada del mismo resultado')
        token=f.WORK_ID.set(a['work_id'])
        try:self.assertEqual(f.load_scope(Path(a['repo']))['revision'],2)
        finally:f.WORK_ID.reset(token)
        revised['delivery_id']='otra-entrega'
        with self.assertRaisesRegex(team.TeamError,'delivery_id'):team.amend(self.repo,self.actor,'A',{'contract':revised},'intento de cambiar identidad')
    def test_concurrent_dispatch_cannot_assign_same_task_twice(self):
        self.plan(self.task('A','alpha/value.txt'))
        request=json.dumps({'repo':str(self.repo),'actor':self.actor,'action':'reserve','task':'A'}).encode()
        processes=[subprocess.Popen([sys.executable,'-B',str(Path(team.__file__))],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE) for _ in range(2)]
        for p in processes:p.stdin.write(request);p.stdin.close();p.stdin=None
        results=[p.communicate(timeout=30) for p in processes]
        self.assertEqual(sorted(p.returncode for p in processes),[0,1])
        self.assertEqual(team.status(self.repo)['occupied_slots'],1)
        self.assertEqual(len(list((self.repo/'.software-factory/checkouts').iterdir())),1)
    def test_settlement_without_ready_preserves_reservations_and_requires_resume(self):
        self.plan(self.task('A','alpha/value.txt'));a=self.start('A')
        team.settled(self.repo,self.actor,a['child_id'],'reconciled-idle')
        self.assertEqual(team.read(self.repo)['tasks'][0]['status'],'interrupted')
        self.assertTrue((Path(a['repo'])/'.software-factory/owner.json').exists())
        self.assertEqual(team.status(self.repo)['occupied_slots'],1)

    def test_failed_start_retry_preserves_checkout_and_rotates_binding_token(self):
        self.plan(self.task('A','alpha/value.txt'));a=team.reserve(self.repo,self.actor,'A')
        team.update(self.repo,self.actor,'A','interrupted','falló antes de crear hijo')
        retry=team.retry_reserve(self.repo,self.actor,'A','runtime confirma ausencia de hijo')
        self.assertEqual(retry['repo'],a['repo']);self.assertNotEqual(retry['token'],a['token'])
        with self.assertRaises(team.TeamError):team.bind(self.repo,self.actor,'A','old',a['token'])
        team.bind(self.repo,self.actor,'A','new',retry['token'])
    def test_light_documentation_keeps_its_scope_after_other_delivery_is_integrated(self):
        tasks=[self.task('A','alpha/value.txt'),self.task('B','beta/value.txt')]
        for task in tasks:
            c=task['contract'];c.update(preservation_mode='light',light_reason='Texto informativo',light_paths=task['write_paths'])
            c['tasks'][0].update(risk_level='low',risk_reason='Solo texto',preservation=[])
        self.plan(*tasks);a=self.start('A');b=self.start('B')
        for t in (a,b):
            token=f.WORK_ID.set(t['work_id']);repo=Path(t['repo'])
            try:
                f.seal_scope(repo);(repo/t['write_paths'][0]).write_text('before after\n');self.git(repo,'add','.');self.git(repo,'commit','-qm',t['id'])
                with patch.object(f,'call_judge',side_effect=self.judge),patch.dict('os.environ',{'FACTORY_SPLIT_JUDGES':'1'}),contextlib.redirect_stdout(io.StringIO()):self.assertEqual(f.evaluate(repo,True),0)
            finally:f.WORK_ID.reset(token)
            team.update(self.repo,self.actor,t['id'],'ready','documento comprobado',child=t['child_id']);team.settled(self.repo,self.actor,t['child_id'],'completed')
        team.integration(self.repo,self.actor,'A');team.integration(self.repo,self.actor,'A',True)
        lease=team.integration(self.repo,self.actor,'B');self.git(b['repo'],'rebase',lease['target_head'])
        token=f.WORK_ID.set(b['work_id'])
        try:
            with patch.object(f,'call_judge',side_effect=self.judge),patch.dict('os.environ',{'FACTORY_SPLIT_JUDGES':'1'}),contextlib.redirect_stdout(io.StringIO()):self.assertEqual(f.evaluate(Path(b['repo']),True),0)
        finally:f.WORK_ID.reset(token)
        team.integration(self.repo,self.actor,'B',True)
    def test_reevaluation_mark_is_consumed_once_and_only_for_its_repo(self):
        # Lección del 2026-12-05 (P363): consume_reevaluation comparaba Path contra
        # str y la marca authorize_reevaluate nunca se consumía; la entrega quedaba
        # bloqueada para siempre con la autorización ya puesta.
        self.plan(self.task('A','alpha/value.txt'));a=self.start('A')
        state=team.read(self.repo);directory=team.state_folder(self.repo,state['owner'])
        team.task_of(state,'A')['reevaluate_authorized']=True;team.save(directory,state,'test-authorize','A')
        self.assertFalse(team.consume_reevaluation(self.repo,a['work_id'],str(self.repo.resolve())))
        self.assertTrue(team.consume_reevaluation(self.repo,a['work_id'],str(Path(a['repo']).resolve())))
        self.assertFalse(team.task_of(team.read(self.repo),'A').get('reevaluate_authorized'))
        self.assertFalse(team.consume_reevaluation(self.repo,a['work_id'],str(Path(a['repo']).resolve())))
