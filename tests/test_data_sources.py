"""Tests de data_sources en el contrato (v11): data_contract + e2e_fixture.

Uso: python3 -m unittest discover -s tests -q   (desde el directorio del preset)
"""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path

FACTORY = str(Path(__file__).resolve().parent.parent / 'factory.py')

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

def contract(criteria):
    return {'version': 1, 'objective': 'Prueba data_sources',
            'request': 'Arreglá la búsqueda de celulares con el rango de precio',
            'tasks': [{'id': 'T-1', 'criteria': criteria,
                       'tests': [['grep', '-q', 'hola', 'a.txt']], 'ui': False}]}

class DataSources(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sin_data_sources_sigue_igual(self):
        repo = make_repo(self.tmp, 's-ds-1', contract([{'id': 'C-01', 'text': 'rango aplicado'}]))
        p = run(['check', '--repo', str(repo), '--work-id', 's-ds-1'])
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_data_sources_exige_data_contract_y_e2e_fixture(self):
        criteria = [
            {'id': 'C-01', 'text': 'rango aplicado', 'kind': 'data_contract'},
            {'id': 'C-02', 'text': 'sin juguetes en celulares con fixture real', 'kind': 'e2e_fixture'},
        ]
        repo = make_repo(self.tmp, 's-ds-2', contract(criteria))
        repo_task = repo / '.software-factory' / 'work' / 's-ds-2' / 'contract.json'
        data = json.loads(repo_task.read_text())
        data['tasks'][0]['data_sources'] = ['celulares']
        repo_task.write_text(json.dumps(data), encoding='utf-8')
        p = run(['check', '--repo', str(repo), '--work-id', 's-ds-2'])
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_data_sources_sin_e2e_fixture_rechazado(self):
        criteria = [{'id': 'C-01', 'text': 'rango aplicado', 'kind': 'data_contract'}]
        repo = make_repo(self.tmp, 's-ds-3', contract(criteria))
        repo_task = repo / '.software-factory' / 'work' / 's-ds-3' / 'contract.json'
        data = json.loads(repo_task.read_text())
        data['tasks'][0]['data_sources'] = ['celulares']
        repo_task.write_text(json.dumps(data), encoding='utf-8')
        p = run(['check', '--repo', str(repo), '--work-id', 's-ds-3'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('e2e_fixture', p.stderr)

    def test_data_sources_sin_data_contract_rechazado(self):
        criteria = [{'id': 'C-01', 'text': 'sin juguetes con fixture real', 'kind': 'e2e_fixture'}]
        repo = make_repo(self.tmp, 's-ds-4', contract(criteria))
        repo_task = repo / '.software-factory' / 'work' / 's-ds-4' / 'contract.json'
        data = json.loads(repo_task.read_text())
        data['tasks'][0]['data_sources'] = ['celulares']
        repo_task.write_text(json.dumps(data), encoding='utf-8')
        p = run(['check', '--repo', str(repo), '--work-id', 's-ds-4'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('data_contract', p.stderr)

    def test_data_sources_duplicados_rechazado(self):
        repo = make_repo(self.tmp, 's-ds-5', contract([
            {'id': 'C-01', 'text': 'x', 'kind': 'data_contract'},
            {'id': 'C-02', 'text': 'y', 'kind': 'e2e_fixture'}]))
        repo_task = repo / '.software-factory' / 'work' / 's-ds-5' / 'contract.json'
        data = json.loads(repo_task.read_text())
        data['tasks'][0]['data_sources'] = ['celulares', 'celulares']
        repo_task.write_text(json.dumps(data), encoding='utf-8')
        p = run(['check', '--repo', str(repo), '--work-id', 's-ds-5'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('únicos', p.stderr)

    def test_kind_invalido_rechazado(self):
        repo = make_repo(self.tmp, 's-ds-6', contract([{'id': 'C-01', 'text': 'x', 'kind': 'visual'}]))
        p = run(['check', '--repo', str(repo), '--work-id', 's-ds-6'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('kind', p.stderr)

if __name__ == '__main__':
    unittest.main()
