"""Tests U2 del preset (PF-1/2/4/5/6/7/8): estado de sesión, cola, start-work
con reclaim, limpieza de end-work, dedup de jueces de texto, techo de rondas y
smoke de producción en verify-goal.

Uso: python3 -m unittest discover -s tests -q   (desde el directorio del preset)
"""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

FACTORY = str(Path(__file__).resolve().parent.parent / 'factory.py')
sys.path.insert(0, str(Path(FACTORY).parent))
import factory  # noqa: E402

def run(args, cwd=None, timeout=120, check=False):
    p = subprocess.run([sys.executable, FACTORY, *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if check and p.returncode != 0:
        raise AssertionError(f'{args} salió {p.returncode}: {p.stdout} {p.stderr}')
    return p

CONTRACT = {'version': 1, 'objective': 'Prueba CLI',
            'request': 'Hacé que a.txt contenga hola y que el test lo verifique',
            'tasks': [{'id': 'T-1', 'criteria': [{'id': 'C-01', 'text': 'a.txt contiene hola'}],
                       'tests': [['grep', '-q', 'hola', 'a.txt']], 'ui': False}]}

def make_repo(tmp, work_id='s-test-u2', backlog=None):
    repo = Path(tmp) / 'repo'
    (repo / '.software-factory' / 'work' / work_id).mkdir(parents=True)
    (repo / '.software-factory' / 'work' / work_id / 'contract.json').write_text(json.dumps(CONTRACT), encoding='utf-8')
    subprocess.run(['git', 'init', '-q'], cwd=repo, check=True)
    subprocess.run(['git', 'config', 'user.email', 't@t'], cwd=repo, check=True)
    subprocess.run(['git', 'config', 'user.name', 't'], cwd=repo, check=True)
    (repo / 'a.txt').write_text('hola\n')
    if backlog:
        (repo / 'specs').mkdir()
        (repo / 'specs' / 'backlog.md').write_text(backlog, encoding='utf-8')
    subprocess.run(['git', 'add', '-A'], cwd=repo, check=True)
    subprocess.run(['git', 'commit', '-qm', 'init'], cwd=repo, check=True)
    return repo

BACKLOG = """# Backlog
| T-9 | Primera tarea | Alta | PENDIENTE | algo |
| T-10 | Segunda tarea | Alta | PENDIENTE | otra |

## Notas
- algo
"""

class EstadoYCola(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_save_y_resume_state(self):
        repo = make_repo(self.tmp)
        run(['init-scope', '--repo', str(repo), '--work-id', 's-test-u2'], check=True)
        p = run(['save-state', '--repo', str(repo), '--work-id', 's-test-u2',
                 '--queue', 'T-9,T-10', '--note', 'cola del dueño'])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        state = json.loads((repo / '.software-factory' / 'state.json').read_text())
        self.assertEqual(state['queue'], ['T-9', 'T-10'])
        self.assertEqual(state['work_id'], 's-test-u2')
        r = run(['resume-state', '--repo', str(repo)])
        self.assertEqual(r.returncode, 0)
        resumed = json.loads(r.stdout)
        self.assertEqual(resumed['queue'], ['T-9', 'T-10'])

    def test_next_prefiere_cola_y_luego_backlog(self):
        repo = make_repo(self.tmp, backlog=BACKLOG)
        r = run(['next', '--repo', str(repo)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        prop = json.loads(r.stdout)
        self.assertEqual(prop['id'], 'T-9')
        self.assertIn('Primera', prop['title'])
        run(['save-state', '--repo', str(repo), '--work-id', 's-test-u2',
             '--queue', 'T-10', '--done', 'T-9'], check=True)
        r = run(['next', '--repo', str(repo)])
        prop = json.loads(r.stdout)
        self.assertEqual(prop['id'], 'T-10')


class StartWorkYReclaim(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_preserva_reserva_ajena_y_reserva_solo_worktree_nuevo(self):
        repo = make_repo(self.tmp)
        stale = json.dumps({'work_id': 's-vieja-plantilla', 'created_at': '2026-11-10T00:00:00+00:00'})
        (repo / '.software-factory' / 'owner.json').write_text(stale, encoding='utf-8')
        p = run(['start-work', '--repo', str(repo), '--work-id', 's-nueva-u1', '--name', 'u1'])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((repo / '.software-factory' / 'owner.json').read_text(), stale)
        wt = repo / '.software-factory' / 'checkouts' / 'u1'
        self.assertTrue((wt / '.git').exists())
        branch = subprocess.run(['git', 'branch', '--list', 'factory/u1'], cwd=repo, capture_output=True, text=True).stdout
        self.assertIn('factory/u1', branch)
        owner = json.loads((wt / '.software-factory' / 'owner.json').read_text())
        self.assertEqual(owner['work_id'], 's-nueva-u1')

    def test_end_work_conserva_worktree_rama_y_copia_evidencia(self):
        repo = make_repo(self.tmp)
        run(['start-work', '--repo', str(repo), '--work-id', 's-nueva-u1', '--name', 'u1'], check=True)
        wt = repo / '.software-factory' / 'checkouts' / 'u1'
        (wt / '.software-factory' / 'work' / 's-nueva-u1').mkdir(parents=True)
        (wt / '.software-factory' / 'work' / 's-nueva-u1' / 'contract.json').write_text('evidencia', encoding='utf-8')
        (wt / '.software-factory' / 'owner.json').write_text(json.dumps({'work_id': 's-nueva-u1'}), encoding='utf-8')
        p = run(['end-work', '--repo', str(wt), '--work-id', 's-nueva-u1'])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(wt.exists())
        branches = subprocess.run(['git', 'branch', '--list', 'factory/u1'], cwd=repo, capture_output=True, text=True).stdout
        self.assertIn('factory/u1', branches)
        self.assertTrue((repo / '.software-factory' / 'work' / 's-nueva-u1' / 'contract.json').exists(),
                        'la evidencia debe copiarse al repo principal antes de podar el worktree')


def verdict_ok():
    return {'verdict': 'pass', 'score': 9, 'blocking': [],
            'checks': [{'id': 'C-01', 'status': 'pass', 'evidence': 'evidencia concreta'}]}

def judge_response(content):
    resp = mock.Mock()
    resp.status_code = 200
    resp.json.return_value = {
        'model': factory.MODEL,
        'usage': {'opencode': {'billing_source': 'go'}, 'prompt_tokens': 10, 'completion_tokens': 5},
        'choices': [{'message': {'content': content}}]}
    return resp

def goal_ok():
    return {'verdict': 'pass', 'score': 9, 'blocking': [],
            'checks': [{'id': 'T-1__C-01', 'status': 'pass', 'evidence': 'evidencia concreta'}]}

def smart_judge():
    """Contesta según el rol del prompt: combinado (claves por rol), goal
    (criterios T-1__C-01) o texto separado (un veredicto simple)."""
    def side_effect(url, **kw):
        prompt = kw['json']['messages'][1]['content']
        if 'ROL tests:' in prompt:
            content = json.dumps({'tests': verdict_ok(), 'quality': verdict_ok(), 'requirements': verdict_ok()})
        elif 'ROL: goal' in prompt:
            content = json.dumps(goal_ok())
        else:
            content = json.dumps(verdict_ok())
        return judge_response(content)
    return side_effect

class DedupYTecho(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        for k in ('FACTORY_SPLIT_JUDGES', 'FACTORY_ALLOW_RETRY', 'FACTORY_MAX_EVAL_ROUNDS', 'FACTORY_MAX_JUDGE_TOKENS'):
            os.environ.pop(k, None)

    def tearDown(self):
        for k in ('FACTORY_SPLIT_JUDGES', 'FACTORY_ALLOW_RETRY', 'FACTORY_MAX_EVAL_ROUNDS', 'FACTORY_MAX_JUDGE_TOKENS'):
            os.environ.pop(k, None)

    def _repo(self):
        repo = make_repo(self.tmp)
        run(['init-scope', '--repo', str(repo), '--work-id', 's-test-u2'], check=True)
        factory.WORK_ID.set('s-test-u2')
        self.addCleanup(factory.WORK_ID.set, None)
        return repo

    def _report(self, repo):
        return json.loads((repo / '.software-factory' / 'work' / 's-test-u2' / 'report.json').read_text())

    def test_jueces_de_texto_en_una_sola_llamada(self):
        repo = self._repo()
        with mock.patch('requests.post', side_effect=smart_judge()) as post:
            code = factory.evaluate(repo, True)
        self.assertEqual(code, 0, self._report(repo)['errors'])
        self.assertEqual(post.call_count, 2, 'texto combinado (1) + goal (1); con dedup no van 4 llamadas')
        roles = sorted(j['role'] for j in self._report(repo)['tasks'][0]['judges'])
        self.assertEqual(roles, ['quality', 'requirements', 'tests'])


    def test_ids_ajenos_del_juez_combinado_se_aclaran(self):
        repo = self._repo()
        wrong = json.dumps({'tests': {'verdict': 'pass', 'score': 9, 'blocking': [], 'checks': [{'id': 'COBERTURA', 'status': 'pass', 'evidence': 'evidencia'}]},
                            'quality': {'verdict': 'pass', 'score': 9, 'blocking': [], 'checks': [{'id': 'COBERTURA', 'status': 'pass', 'evidence': 'evidencia'}]},
                            'requirements': {'verdict': 'pass', 'score': 9, 'blocking': [], 'checks': [{'id': 'COBERTURA', 'status': 'pass', 'evidence': 'evidencia'}]}})
        good = json.dumps({'tests': verdict_ok(), 'quality': verdict_ok(), 'requirements': verdict_ok()})
        respuestas = [judge_response(wrong), judge_response(good), judge_response(json.dumps(goal_ok()))]
        with mock.patch('requests.post', side_effect=respuestas) as post:
            code = factory.evaluate(repo, True)
        self.assertEqual(code, 0, self._report(repo)['errors'])
        self.assertEqual(post.call_count, 3, 'combinado (1) + aclaración de IDs (1) + goal (1)')
        roles = sorted(j['role'] for j in self._report(repo)['tasks'][0]['judges'])
        self.assertEqual(roles, ['quality', 'requirements', 'tests'])

    def test_split_judges_restaura_llamadas_separadas(self):
        repo = self._repo()
        os.environ['FACTORY_SPLIT_JUDGES'] = '1'
        with mock.patch('requests.post', side_effect=smart_judge()) as post:
            code = factory.evaluate(repo, True)
        self.assertEqual(code, 0, self._report(repo)['errors'])
        self.assertEqual(post.call_count, 4, 'separadas: tests + quality + requirements + goal')

    def test_techo_de_rondas_fallidas(self):
        repo = self._repo()
        fail = json.dumps({'verdict': 'fail', 'score': 5, 'blocking': ['falta algo'],
                           'checks': [{'id': 'C-01', 'status': 'fail', 'evidence': 'sin evidencia'}]})
        os.environ['FACTORY_MAX_EVAL_ROUNDS'] = '2'
        with mock.patch('requests.post', return_value=judge_response(fail)):
            self.assertEqual(factory.evaluate(repo, True), 1)
            self.assertEqual(factory.evaluate(repo, True), 1)
            self.assertEqual(factory.evaluate(repo, True), 1)
        errors = self._report(repo)['errors']
        self.assertTrue(any('ronda' in e for e in errors), errors)
        os.environ['FACTORY_ALLOW_RETRY'] = '1'
        with mock.patch('requests.post', return_value=judge_response(fail)):
            self.assertEqual(factory.evaluate(repo, True), 1, 'con ALLOW_RETRY el techo no bloquea; falla por jueces')
        self.assertNotIn('tope', ' '.join(self._report(repo)['errors']), 'con ALLOW_RETRY no debe mencionar el techo')


class SmokeEnCierre(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ.pop('FACTORY_SMOKE_URL', None)

    def tearDown(self):
        os.environ.pop('FACTORY_SMOKE_URL', None)

    def _repo_con_smoke(self, contenido):
        repo = make_repo(tempfile.mkdtemp())
        (repo / 'scripts').mkdir()
        (repo / 'scripts' / 'smoke-production.sh').write_text(contenido, encoding='utf-8')
        return repo

    def test_smoke_url_sin_script_bloquea(self):
        repo = make_repo(self.tmp)
        os.environ['FACTORY_SMOKE_URL'] = 'https://ejemplo.test'
        with self.assertRaises(factory.FactoryError):
            factory.run_production_smoke(repo)

    def test_smoke_falla_y_pasa(self):
        os.environ['FACTORY_SMOKE_URL'] = 'https://ejemplo.test'
        malo = self._repo_con_smoke('#!/usr/bin/env bash\nexit 1\n')
        with self.assertRaises(factory.FactoryError):
            factory.run_production_smoke(malo)
        bueno = self._repo_con_smoke('#!/usr/bin/env bash\necho "smoke ok contra $BASE_URL"\n')
        self.assertIsNone(factory.run_production_smoke(bueno))

if __name__ == '__main__':
    unittest.main()
