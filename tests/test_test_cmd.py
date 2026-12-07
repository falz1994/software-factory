"""Tests de factory.py test (v11): evaluación focalizada sin jueces ni reporte.

Uso: python3 -m unittest discover -s tests -q   (desde el directorio del preset)
"""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path

FACTORY = str(Path(__file__).resolve().parent.parent / 'factory.py')

def run(args, cwd=None, timeout=120):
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

def contract(tests):
    return {'version': 1, 'objective': 'Prueba test',
            'request': 'Que a.txt contenga hola',
            'tasks': [{'id': 'T-1', 'criteria': [{'id': 'C-01', 'text': 'a.txt contiene hola'}],
                       'tests': tests, 'ui': False}]}

GREEN = [['grep', '-q', 'hola', 'a.txt']]
RED = [['grep', '-q', 'noexiste', 'a.txt']]

class TestCmd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_verde_sin_jueces_ni_reporte(self):
        repo = make_repo(self.tmp, 's-test-1', contract(GREEN))
        p = run(['test', '--repo', str(repo), '--work-id', 's-test-1'])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('✓', p.stdout)
        self.assertIn('evaluate --global', p.stdout)
        self.assertFalse((repo / '.software-factory' / 'work' / 's-test-1' / 'report.json').exists())

    def test_rojo_devuelve_1_y_explica(self):
        repo = make_repo(self.tmp, 's-test-2', contract(RED))
        p = run(['test', '--repo', str(repo), '--work-id', 's-test-2'])
        self.assertEqual(p.returncode, 1)
        self.assertIn('✗', p.stdout)
        self.assertIn('FAIL', p.stdout)
        self.assertFalse((repo / '.software-factory' / 'work' / 's-test-2' / 'report.json').exists())

    def test_requiere_contrato(self):
        repo = make_repo(self.tmp, 's-test-3', contract(GREEN))
        (repo / '.software-factory' / 'work' / 's-test-3' / 'contract.json').unlink()
        p = run(['test', '--repo', str(repo), '--work-id', 's-test-3'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('contract.json', p.stderr)

    def test_no_escribe_evidencia_de_pruebas(self):
        repo = make_repo(self.tmp, 's-test-4', contract(GREEN))
        run(['test', '--repo', str(repo), '--work-id', 's-test-4'])
        runs = repo / '.software-factory' / 'work' / 's-test-4' / 'runs'
        self.assertFalse(runs.exists() and any(runs.iterdir()))

if __name__ == '__main__':
    unittest.main()
