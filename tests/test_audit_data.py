"""Tests de audit-data (v11): inventario de fuentes, violaciones y drift.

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
    (repo / 'backend' / 'uploads' / 'csv').mkdir(parents=True)
    subprocess.run(['git', 'init', '-q'], cwd=repo, check=True)
    subprocess.run(['git', 'config', 'user.email', 't@t'], cwd=repo, check=True)
    subprocess.run(['git', 'config', 'user.name', 't'], cwd=repo, check=True)
    (repo / 'a.txt').write_text('hola\n')
    subprocess.run(['git', 'add', 'a.txt'], cwd=repo, check=True)
    subprocess.run(['git', 'commit', '-qm', 'init'], cwd=repo, check=True)
    return repo

def write_celulares(repo, rows):
    lines = ['tipo,page,link,date,modelo,marca,precio,moneda,condicion,tipo_equipo,uid,codigo_modelo']
    lines += rows
    (repo / 'backend' / 'uploads' / 'csv' / 'scraped_results.csv').write_text('\n'.join(lines) + '\n', encoding='utf-8')

CELULARES_ROWS = [
    'celular,1,https://x/1,2026-11-20,Samsung A07,Samsung,4999,NIO,usado,celular,uid-1,A07',
    'celular,1,https://x/2,2026-11-21,Xiaomi Redmi,Xiaomi,3500,USD,nuevo,celular,uid-2,REDMI-9',
    'juguete,1,https://x/3,2026-11-22,Fisher-Price,Fisher,450,NIO,nuevo,otro,uid-3,',
    'laptop,1,https://x/4,2026-11-23,IdeaPad,Lenovo,18000,NIO,nuevo,otro,uid-4,',
]

class AuditData(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = make_repo(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def evidence_dir(self):
        return self.repo / '.software-factory' / 'evidence' / 'audit-data'

    def test_autodetecta_csv_y_informa_esquema_membresia_precio(self):
        write_celulares(self.repo, CELULARES_ROWS)
        p = run(['audit-data', '--repo', str(self.repo)])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('scraped_results', p.stdout)
        self.assertIn('membresía tipo_equipo', p.stdout)
        self.assertIn('monedas: NIO×3, USD×1', p.stdout)
        ev = sorted(self.evidence_dir().glob('audit-*.json'))
        self.assertEqual(len(ev), 1)
        data = json.loads(ev[-1].read_text())
        src = data['sources']['scraped_results']
        self.assertIn('tipo_equipo', src['headers'])
        self.assertEqual(src['membership']['field'], 'tipo_equipo')
        top = dict(src['membership']['top'])
        self.assertEqual(top['otro'], 2)
        self.assertEqual(top['celular'], 2)
        self.assertEqual(src['price']['currencies'], [['NIO', 3], ['USD', 1]])

    def test_membership_expected_detecta_intrusos_y_fail_on_violation(self):
        write_celulares(self.repo, CELULARES_ROWS)
        decl = self.repo / '.software-factory' / 'data'
        decl.mkdir(parents=True)
        (decl / 'sources.json').write_text(json.dumps({
            'version': 1,
            'sources': [{'name': 'celulares', 'path': 'backend/uploads/csv/scraped_results.csv',
                         'membership_field': 'tipo_equipo',
                         'membership_expected': ['celular', 'telefono', 'smartphone', 'movil']}],
        }), encoding='utf-8')
        p = run(['audit-data', '--repo', str(self.repo)])
        self.assertEqual(p.returncode, 0)
        self.assertIn('otro×2', p.stdout)
        p2 = run(['audit-data', '--repo', str(self.repo), '--fail-on-violation'])
        self.assertEqual(p2.returncode, 1)
        self.assertIn('FAIL', p2.stdout)

    def test_sin_violacion_cuando_la_membresia_cumple(self):
        write_celulares(self.repo, CELULARES_ROWS[:2])
        decl = self.repo / '.software-factory' / 'data'
        decl.mkdir(parents=True)
        (decl / 'sources.json').write_text(json.dumps({
            'version': 1,
            'sources': [{'name': 'celulares', 'path': 'backend/uploads/csv/scraped_results.csv',
                         'membership_field': 'tipo_equipo',
                         'membership_expected': ['celular']}],
        }), encoding='utf-8')
        p = run(['audit-data', '--repo', str(self.repo), '--fail-on-violation'])
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn('Sin violaciones', p.stdout)

    def test_drift_detecta_cambio_de_esquema_y_membresia(self):
        write_celulares(self.repo, CELULARES_ROWS)
        run_ok(['audit-data', '--repo', str(self.repo)])
        write_celulares(self.repo, CELULARES_ROWS + ['celular,1,https://x/5,2026-11-24,TCL 70,TCL,5200,NIO,nuevo,celular,uid-5,'])
        header = (self.repo / 'backend' / 'uploads' / 'csv' / 'scraped_results.csv').read_text()
        header = header.replace(',codigo_modelo\n', ',codigo_modelo,gsm_status\n')
        (self.repo / 'backend' / 'uploads' / 'csv' / 'scraped_results.csv').write_text(header, encoding='utf-8')
        p = run(['audit-data', '--repo', str(self.repo)])
        self.assertEqual(p.returncode, 0)
        self.assertIn('drift', p.stdout)
        ev = sorted(self.evidence_dir().glob('audit-*.json'))
        data = json.loads(ev[-1].read_text())
        drift = data['sources']['scraped_results']['drift']
        self.assertIn('gsm_status', drift['headers_added'])
        self.assertEqual(drift['rows_delta'], 1)
        self.assertIsNotNone(data['previous_audit'])

    def test_sources_json_invalido_falla(self):
        decl = self.repo / '.software-factory' / 'data'
        decl.mkdir(parents=True)
        (decl / 'sources.json').write_text('{"version":2,"sources":[]}', encoding='utf-8')
        p = run(['audit-data', '--repo', str(self.repo)])
        self.assertEqual(p.returncode, 2)
        self.assertIn('sources.json', p.stderr)

    def test_sin_fuentes_error_claro(self):
        p = run(['audit-data', '--repo', str(self.repo)])
        self.assertEqual(p.returncode, 2)
        self.assertIn('--csv-dir', p.stderr)

    def test_json_flag_imprime_evidencia(self):
        write_celulares(self.repo, CELULARES_ROWS)
        p = run(['audit-data', '--repo', str(self.repo), '--json'])
        self.assertEqual(p.returncode, 0)
        data = json.loads(p.stdout)
        self.assertIn('scraped_results', data['sources'])
        self.assertEqual(len(list(self.evidence_dir().glob('audit-*.json'))), 1)

if __name__ == '__main__':
    unittest.main()
