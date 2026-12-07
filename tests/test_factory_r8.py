"""Tests de la ronda 8: annotate/watch/gc, diff 0, vigencia por código,
aclaración de jueces por criterios omitidos.

Uso: python3 -m unittest discover -s tests -q   (desde el directorio del preset)
"""
import datetime as dt
import fcntl
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

PRESET = Path(__file__).resolve().parent.parent
FACTORY = str(PRESET / 'factory.py')

spec = importlib.util.spec_from_file_location('factory_r8_module', FACTORY)
factory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(factory)


def run(args, cwd=None, timeout=90, check=False):
    p = subprocess.run([sys.executable, FACTORY, *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if check and p.returncode != 0:
        raise AssertionError(f'{args} salió {p.returncode}: {p.stdout} {p.stderr}')
    return p


BACKLOG = """# Backlog

| ID | Tarea | Prioridad | Estado | Evidencia |
|---|---|---|---|---|
| T-84 | Asistente de alta de tienda | Alta | EN REVISIÓN | implementado, commit 922369f |
| T-85 | Otra tarea | Media | PENDIENTE | |
"""

CONTRACT = {'version': 1, 'backlog_id': 'T-84', 'objective': 'Prueba ronda 8',
            'request': 'Hacé que a.txt contenga hola',
            'tasks': [{'id': 'T-1', 'criteria': [{'id': 'C-01', 'text': 'a.txt contiene hola'}],
                       'tests': [['grep', '-q', 'hola', 'a.txt']], 'ui': False}]}


def make_repo(tmp, work_id, contract=CONTRACT, backlog=False):
    repo = Path(tmp) / 'repo'
    (repo / '.software-factory' / 'work' / work_id).mkdir(parents=True)
    (repo / '.software-factory' / 'work' / work_id / 'contract.json').write_text(json.dumps(contract), encoding='utf-8')
    if backlog:
        (repo / 'specs').mkdir()
        (repo / 'specs' / 'backlog.md').write_text(BACKLOG, encoding='utf-8')
    subprocess.run(['git', 'init', '-q'], cwd=repo, check=True)
    subprocess.run(['git', 'config', 'user.email', 't@t'], cwd=repo, check=True)
    subprocess.run(['git', 'config', 'user.name', 't'], cwd=repo, check=True)
    (repo / 'a.txt').write_text('hola\n')
    if backlog:
        subprocess.run(['git', 'add', 'specs'], cwd=repo, check=True)
    subprocess.run(['git', 'add', 'a.txt'], cwd=repo, check=True)
    subprocess.run(['git', 'commit', '-qm', 'init'], cwd=repo, check=True)
    return repo


class Annotate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = make_repo(self.tmp, 's-r8-ann', backlog=True)

    def test_annotate_actualiza_fila_y_guarda_evidencia(self):
        p = run(['annotate', '--repo', str(self.repo), '--work-id', 's-r8-ann',
                 '--task', 'T-84', '--state', 'TERMINADA por decisión del dueño', '--note', 'publicada en pos.prexia.app'])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        row = [l for l in (self.repo / 'specs' / 'backlog.md').read_text().splitlines() if l.startswith('| T-84')]
        self.assertEqual(len(row), 1)
        self.assertIn('TERMINADA por decisión del dueño', row[0])
        self.assertIn('publicada en pos.prexia.app', row[0])
        ev = self.repo / '.software-factory' / 'work' / 's-r8-ann' / 'evidence.md'
        self.assertTrue(ev.is_file())
        self.assertIn('T-84', ev.read_text())
        self.assertFalse((self.repo / '.software-factory' / 'owner.json').exists(), 'annotate no debe reservar')

    def test_annotate_rechaza_tarea_desconocida(self):
        p = run(['annotate', '--repo', str(self.repo), '--work-id', 's-r8-ann', '--task', 'T-999', '--note', 'x'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('backlog_id=T-999', p.stderr)

    def test_annotate_requiere_work_id(self):
        p = run(['annotate', '--repo', str(self.repo), '--task', 'T-84', '--note', 'x'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('--work-id', p.stderr)

    def test_annotate_es_idempotente(self):
        args = ['annotate', '--repo', str(self.repo), '--work-id', 's-r8-ann', '--task', 'T-84', '--state', 'HECHO', '--note', 'ok']
        run(args, check=True)
        before = (self.repo / 'specs' / 'backlog.md').read_text()
        p = run(args)
        self.assertEqual(p.returncode, 0)
        self.assertIn('nada que cambiar', p.stdout)
        self.assertEqual(before, (self.repo / 'specs' / 'backlog.md').read_text())

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)


class Watch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = make_repo(self.tmp, 's-r8-watch')
        self.folder = self.repo / '.software-factory' / 'work' / 's-r8-watch'

    def test_watch_sin_actividad_agota(self):
        p = run(['watch', '--repo', str(self.repo), '--work-id', 's-r8-watch', '--timeout', '2'], timeout=30)
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn('agotado', p.stdout)

    def test_watch_devuelve_reporte_previo(self):
        (self.folder / 'report.json').write_text(json.dumps({'status': 'passed', 'run_id': 'x', 'plain': {'changes': [{'what': 'algo', 'where': 'Panel'}]}}))
        p = run(['watch', '--repo', str(self.repo), '--work-id', 's-r8-watch', '--timeout', '5'], timeout=30)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn('passed', p.stdout)
        self.assertIn('previo', p.stdout)

    def test_watch_con_evaluacion_activa_espera_y_agota(self):
        lock = self.folder / 'evaluation.lock'
        lock.write_text('')
        held = open(lock, 'a')
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            p = run(['watch', '--repo', str(self.repo), '--work-id', 's-r8-watch', '--timeout', '2'], timeout=30)
            self.assertEqual(p.returncode, 3)
            self.assertIn('evaluación en curso', p.stdout)
        finally:
            held.close()

    def test_watch_muestra_progreso(self):
        (self.folder / 'progress.json').write_text(json.dumps({'stage': 'jueces', 'detail': 'T-1'}))
        p = run(['watch', '--repo', str(self.repo), '--work-id', 's-r8-watch', '--timeout', '2'], timeout=30)
        self.assertEqual(p.returncode, 3)
        self.assertIn('jueces', p.stdout)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)


class Gc(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = make_repo(self.tmp, 's-r8-gc')
        self.root = self.repo / '.software-factory'

    def test_gc_reporta_y_aplica(self):
        lock = self.root / 'evaluation.lock'
        lock.write_text('')
        wl = self.root / 'workspace.lock'
        wl.write_text('')
        stale = self.root / 'work' / 's-r8-gc' / 'evaluation.lock'
        stale.write_text('')
        owner = self.root / 'owner.json'
        old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=8)).isoformat()
        owner.write_text(json.dumps({'work_id': 's-vieja-1', 'created_at': old}))
        ghost = self.root / 'checkouts' / 't84-ghost'
        ghost.mkdir(parents=True)
        (ghost / 'quedo.txt').write_text('huérfano\n')
        hold = self.root / 'hold'
        hold.mkdir(exist_ok=True)
        big = hold / 'respaldo.tar.gz'
        big.write_bytes(b'x' * (11 * 1000 * 1000))
        p = run(['gc', '--repo', str(self.repo)], check=True)
        out = p.stdout
        self.assertIn('s-vieja-1', out)
        self.assertIn('t84-ghost', out)
        self.assertIn('respaldo.tar.gz', out)
        p = run(['gc', '--repo', str(self.repo), '--apply'], check=True)
        self.assertIn('Lock muerto eliminado', p.stdout)
        self.assertIn('Reserva huérfana liberada', p.stdout)
        self.assertIn('Checkout no registrado preservado', p.stdout)
        recovered=list((self.root/'recovered-checkouts').glob('*/t84-ghost/quedo.txt'))
        self.assertEqual(len(recovered),1)
        self.assertEqual(recovered[0].read_text(),'huérfano\n')
        self.assertFalse(owner.exists())
        self.assertFalse(ghost.exists())
        self.assertFalse(lock.exists())
        self.assertFalse(wl.exists())
        self.assertTrue(big.exists(), 'gc no borra hold, solo lo reporta')
        self.assertTrue((self.root / 'work' / 's-r8-gc' / 'contract.json').exists(), 'gc no toca evidencia')

    def test_gc_conserva_reserva_reciente(self):
        owner = self.root / 'owner.json'
        fresh = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)).isoformat()
        owner.write_text(json.dumps({'work_id': 's-r8-gc', 'created_at': fresh}))
        p = run(['gc', '--repo', str(self.repo), '--apply'], check=True)
        self.assertNotIn('Reserva huérfana', p.stdout)
        self.assertTrue(owner.exists())

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)


class DiffCero(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        roto = dict(CONTRACT)
        roto['tasks'] = [{'id': 'T-1', 'criteria': [{'id': 'C-01', 'text': 'a.txt contiene adios'}],
                          'tests': [['grep', '-q', 'adios', 'a.txt']], 'ui': False}]
        self.repo = make_repo(self.tmp, 's-r8-zero', roto)
        run(['init-scope', '--repo', str(self.repo), '--work-id', 's-r8-zero'], check=True)

    def test_evaluate_con_diff_cero_emite_aviso_y_falla(self):
        p = run(['evaluate', '--global', '--repo', str(self.repo), '--work-id', 's-r8-zero'], timeout=120)
        self.assertIn('AVISO: el diff es 0 caracteres', p.stdout)
        self.assertNotIn('Evaluando', p.stdout, 'la prueba fallida no debe llegar a jueces')
        report = json.loads((self.repo / '.software-factory' / 'work' / 's-r8-zero' / 'report.json').read_text())
        self.assertEqual(report['status'], 'failed')

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)


class Vigencia(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = make_repo(self.tmp, 's-r8-vig', backlog=True)
        run(['init-scope', '--repo', str(self.repo), '--work-id', 's-r8-vig'], check=True)

    def _report(self):
        folder = self.repo / '.software-factory' / 'work' / 's-r8-vig'
        scope = json.loads((folder / 'scope.json').read_text())
        return {'version': 1, 'status': 'passed', 'created_at': '2026-01-01T00:00:00Z',
                'contract_hash': factory.digest((folder / 'contract.json').read_bytes()), 'tasks': [], 'errors': [],
                'run_id': '20260101T000000-' + 'a' * 32, 'mode': 'global',
                'scope_hash': factory.digest(factory.canonical(scope).encode()),
                'base_head': scope['base_head'],
                'candidate_hash': factory.candidate_digest(self.repo),
                'code_hash': factory.code_digest(self.repo),
                'judge_token_budget': {'limit': 0, 'used': 0}}

    def test_commit_de_anotacion_invalida_la_vigencia(self):
        folder = self.repo / '.software-factory' / 'work' / 's-r8-vig'
        (folder / 'report.json').write_text(json.dumps(self._report()))
        # anotación de evidencia commiteada
        (self.repo / 'specs' / 'backlog.md').write_text(BACKLOG + '\n| T-90 | anotación | Alta | PENDIENTE | |\n')
        subprocess.run(['git', 'add', 'specs'], cwd=self.repo, check=True)
        subprocess.run(['git', 'commit', '-qm', 'docs: anotación'], cwd=self.repo, check=True)
        p = run(['verify-goal', '--repo', str(self.repo), '--work-id', 's-r8-vig'])
        self.assertIn('El código cambió desde la evaluación.', p.stdout)
        # un cambio de código commiteado SÍ la invalida
        (self.repo / 'cmd').mkdir(exist_ok=True)
        (self.repo / 'cmd' / 'x.go').write_text('package main\n')
        subprocess.run(['git', 'add', 'cmd'], cwd=self.repo, check=True)
        subprocess.run(['git', 'commit', '-qm', 'feat: código'], cwd=self.repo, check=True)
        p = run(['verify-goal', '--repo', str(self.repo), '--work-id', 's-r8-vig'])
        self.assertIn('El código cambió desde la evaluación.', p.stdout)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)


class HelpersJuez(unittest.TestCase):
    def test_missing_check_ids(self):
        v = {'verdict': 'pass', 'blocking': []}
        self.assertEqual(factory._missing_check_ids(v, ['Criterio C-04 sin aprobación y evidencia única.',
                                                        'Criterio C-07 sin aprobación y evidencia única.']),
                         ['C-04', 'C-07'])
        self.assertEqual(factory._missing_check_ids(v, ['El juez no aprobó.']), [])
        self.assertEqual(factory._missing_check_ids({'verdict': 'pass', 'blocking': ['x']}, ['Criterio C-01 sin aprobación y evidencia única.']), [])

    def test_foreign_ids(self):
        v = {'verdict': 'pass', 'blocking': []}
        self.assertTrue(factory._foreign_ids(v, ['El juez devolvió criterios ajenos al contrato.']))
        self.assertFalse(factory._foreign_ids(v, ['Criterio C-01 sin aprobación y evidencia única.']))


if __name__ == '__main__':
    unittest.main()
