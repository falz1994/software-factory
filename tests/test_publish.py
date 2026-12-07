"""Tests de publish (v11): única vía de push con validaciones previas.

Uso: python3 -m unittest discover -s tests -q   (desde el directorio del preset)
"""
import contextlib, importlib.util, io, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

FACTORY = str(Path(__file__).resolve().parent.parent / 'factory.py')
spec = importlib.util.spec_from_file_location('factory_publish_test', FACTORY)
factory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(factory)

def run(args, cwd=None, timeout=60):
    return subprocess.run([sys.executable, FACTORY, *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)

def make_repo(tmp, work_id, contract):
    repo = Path(tmp) / 'repo'
    (repo / '.software-factory' / 'work' / work_id).mkdir(parents=True)
    (repo / '.software-factory' / 'work' / work_id / 'contract.json').write_text(json.dumps(contract), encoding='utf-8')
    subprocess.run(['git', 'init', '-q'], cwd=repo, check=True)
    subprocess.run(['git', 'config', 'user.email', 't@t'], cwd=repo, check=True)
    subprocess.run(['git', 'config', 'user.name', 't'], cwd=repo, check=True)
    (repo / 'a.txt').write_text('hola\n')
    subprocess.run(['git', 'add', 'a.txt'], cwd=repo, check=True)
    subprocess.run(['git', 'commit', '-qm', 'init'], cwd=repo, check=True)
    return repo

CONTRACT = {'version': 1, 'objective': 'Prueba publish',
            'request': 'Hacé que a.txt contenga hola',
            'tasks': [{'id': 'T-1', 'criteria': [{'id': 'C-01', 'text': 'a.txt contiene hola'}],
                       'tests': [['grep', '-q', 'hola', 'a.txt']], 'ui': False}]}

class Publish(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_requiere_work_id(self):
        repo = make_repo(self.tmp, 's-pub-1', CONTRACT)
        p = run(['publish', '--repo', str(repo)])
        self.assertEqual(p.returncode, 2)
        self.assertIn('work-id', p.stderr)

    def test_requiere_reserva_propia(self):
        repo = make_repo(self.tmp, 's-pub-2', CONTRACT)
        p = run(['publish', '--repo', str(repo), '--work-id', 's-pub-2'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('init-scope', p.stderr)

    def test_bloquea_sin_evaluacion_global(self):
        repo = make_repo(self.tmp, 's-pub-3', CONTRACT)
        run(['init-scope', '--repo', str(repo), '--work-id', 's-pub-3'])
        p = run(['publish', '--repo', str(repo), '--work-id', 's-pub-3'])
        self.assertEqual(p.returncode, 1)
        self.assertIn('BLOQUEA', p.stdout)
        self.assertIn('no ejecuta nada', p.stdout)

    def test_nunca_fuerza_y_usa_head_a_rama(self):
        src = Path(FACTORY).read_text()
        self.assertIn("'{local_head}:refs/heads/{branch}'", src)
        self.assertNotIn("push', '--force", src)
        self.assertNotIn("'--force-with-lease'", src)

    def test_remote_no_consultable_error_claro(self):
        repo = make_repo(self.tmp, 's-pub-4', CONTRACT)
        run(['init-scope', '--repo', str(repo), '--work-id', 's-pub-4'])
        # verificación completa imposible sin jueces; comprobamos solo que el
        # mensaje de remoto no se alcanza antes del BLOQUEA de verificaciones
        p = run(['publish', '--repo', str(repo), '--work-id', 's-pub-4', '--remote', 'no-existe'])
        self.assertEqual(p.returncode, 1)
        self.assertIn('BLOQUEA', p.stdout)

    def test_publish_aplica_gate_de_piloto_antes_del_push(self):
        contract = dict(CONTRACT, rollout_gate='pilot.json')
        repo = make_repo(self.tmp, 's-pilot', contract)
        remote = Path(self.tmp) / 'remote.git'
        subprocess.run(['git', 'init', '--bare', '-q', str(remote)], check=True)
        subprocess.run(['git', 'remote', 'add', 'origin', str(remote)], cwd=repo, check=True)
        self.assertEqual(run(['init-scope', '--repo', str(repo), '--work-id', 's-pilot']).returncode, 0)
        token = factory.WORK_ID.set('s-pilot')
        args = SimpleNamespace(branch='main', remote='origin')
        gate = repo / 'pilot.json'
        try:
            # La aprobación de jueces está simulada; el push y el remoto son reales.
            with patch.object(factory, 'verify', side_effect=lambda *a, **kw: []), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(factory.publish_cmd(repo, args), 1)  # ausente
                gate.write_text('{"status":"fail"}')
                self.assertEqual(factory.publish_cmd(repo, args), 1)
                gate.write_text('{"status":"pass"}')
                old = time.time() - 73 * 3600
                os.utime(gate, (old, old))
                self.assertEqual(factory.publish_cmd(repo, args), 1)
                refs = subprocess.check_output(['git', 'ls-remote', str(remote), 'refs/heads/main'], text=True)
                self.assertEqual(refs, '')
                os.utime(gate, None)
                self.assertEqual(factory.publish_cmd(repo, args), 0)
                refs = subprocess.check_output(['git', 'ls-remote', str(remote), 'refs/heads/main'], text=True)
                self.assertTrue(refs.strip())
        finally:
            factory.WORK_ID.reset(token)

    def test_gate_rechaza_ruta_externa_y_fecha_futura(self):
        repo = make_repo(self.tmp, 's-pilot-path', CONTRACT)
        self.assertTrue(factory.rollout_gate_errors(repo, {'rollout_gate': '../pilot.json'}))
        gate = repo / 'pilot.json'
        gate.write_text('{"status":"pass"}')
        future = time.time() + 3600
        os.utime(gate, (future, future))
        self.assertTrue(factory.rollout_gate_errors(repo, {'rollout_gate': 'pilot.json'}))

if __name__ == '__main__':
    unittest.main()
