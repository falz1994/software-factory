"""Tests de golden-add (v11): captura de regresión append-only.

Uso: python3 -m unittest discover -s tests -q   (desde el directorio del preset)
"""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path

FACTORY = str(Path(__file__).resolve().parent.parent / 'factory.py')

def run(args, cwd=None, timeout=60):
    return subprocess.run([sys.executable, FACTORY, *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)

def run_ok(args, cwd=None):
    p = run(args, cwd=cwd)
    if p.returncode != 0:
        raise AssertionError(f'{args} salió {p.returncode}: {p.stdout} {p.stderr}')
    return p

def make_repo(tmp):
    repo = Path(tmp) / 'repo'
    repo.mkdir(parents=True)
    subprocess.run(['git', 'init', '-q'], cwd=repo, check=True)
    return repo

SET = {
    'version': 2,
    'version_notes': 'v2 (2026-11-27): secciones que sirve el motor',
    'cases': [
        {'id': 'A01', 'q': 'iphone', 'group': 'A_con_resultados', 'section': 'celulares', 'expected': 'celulares', 'baseline_count': 40},
        {'id': 'B01', 'q': 'paneles solares', 'group': 'B_sin_resultados', 'section': None, 'expected': 'responder sin inventar', 'baseline_count': 0},
    ],
}

class GoldenAdd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = make_repo(self.tmp)
        self.set_path = self.repo / 'backend' / 'scripts' / 'data' / 'search-golden-set.json'
        self.set_path.parent.mkdir(parents=True)
        self.set_path.write_text(json.dumps(SET), encoding='utf-8')

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def golden(self):
        return json.loads(self.set_path.read_text())

    def test_agrega_caso_con_id_siguiente_y_version_nueva(self):
        p = run(['golden-add', '--repo', str(self.repo),
                 '--set', str(self.set_path),
                 '--q', 'celular de menos de 6000 cordobas',
                 '--group', 'A_con_resultados', '--section', 'celulares',
                 '--expected', '40 teléfonos dentro del rango',
                 '--baseline-count', '40',
                 '--note', 'queja del dueño 2026-11-27 (FISHER-PRICE)'])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('A02', p.stdout)
        gs = self.golden()
        self.assertEqual(gs['version'], 3)
        self.assertIn('A02', gs['version_notes'])
        self.assertIn('celular de menos de 6000 cordobas', gs['version_notes'])
        case = gs['cases'][-1]
        self.assertEqual(case['id'], 'A02')
        self.assertEqual(case['group'], 'A_con_resultados')
        self.assertEqual(case['baseline_count'], 40)
        self.assertIn('added_at', case)
        self.assertIn('added_note', case)

    def test_no_duplica_consulta_existente(self):
        p = run(['golden-add', '--repo', str(self.repo),
                 '--set', str(self.set_path), '--q', 'IPHONE',
                 '--group', 'A_con_resultados'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('ya existe', p.stderr)
        self.assertIn('A01', p.stderr)
        self.assertEqual(self.golden()['version'], 2)

    def test_ids_por_grupo_independientes(self):
        run_ok(['golden-add', '--repo', str(self.repo), '--set', str(self.set_path),
             '--q', 'celular de menos de 6000', '--group', 'A_con_resultados'])
        p = run(['golden-add', '--repo', str(self.repo), '--set', str(self.set_path),
                 '--q', 'cemento con precio', '--group', 'C_por_seccion'])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('C01', p.stdout)

    def test_requiere_q_y_group(self):
        p = run(['golden-add', '--repo', str(self.repo), '--set', str(self.set_path), '--q', 'x'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('--group', p.stderr)
        p2 = run(['golden-add', '--repo', str(self.repo), '--set', str(self.set_path), '--group', 'A'])
        self.assertEqual(p2.returncode, 2)
        self.assertIn('--q', p2.stderr)
        self.assertEqual(self.golden()['version'], 2)

    def test_requiere_set_existente(self):
        p = run(['golden-add', '--repo', str(self.repo), '--set', str(self.repo / 'no.json'),
                 '--q', 'x', '--group', 'A'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('No existe', p.stderr)

if __name__ == '__main__':
    unittest.main()
