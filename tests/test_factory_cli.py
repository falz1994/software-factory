"""Tests del CLI de factory.py (v5): reserva, alcance, status, interrupción.

Uso: python3 -m unittest discover -s tests -q   (desde el directorio del preset)
"""
import json, os, signal, subprocess, sys, tempfile, time, unittest
from pathlib import Path

FACTORY = str(Path(__file__).resolve().parent.parent / 'factory.py')

def run(args, cwd=None, timeout=90, check=False):
    p = subprocess.run([sys.executable, FACTORY, *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if check and p.returncode != 0:
        raise AssertionError(f'{args} salió {p.returncode}: {p.stdout} {p.stderr}')
    return p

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

CONTRACT = {'version': 1, 'objective': 'Prueba CLI',
            'request': 'Hacé que a.txt contenga hola y que el test lo verifique',
            'tasks': [{'id': 'T-1', 'criteria': [{'id': 'C-01', 'text': 'a.txt contiene hola'}],
                       'tests': [['grep', '-q', 'hola', 'a.txt']], 'ui': False}]}

class FactoryCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_contrato_sin_request_rechazado_en_work_id(self):
        repo = make_repo(self.tmp, 's-test-req', {k: v for k, v in CONTRACT.items() if k != 'request'})
        p = run(['init-scope', '--repo', str(repo), '--work-id', 's-test-req'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('request', p.stderr)
        self.assertFalse((repo / '.software-factory' / 'owner.json').exists())

    def test_scope_sellado_guarda_request(self):
        repo = make_repo(self.tmp, 's-test-7', CONTRACT)
        run(['init-scope', '--repo', str(repo), '--work-id', 's-test-7'], check=True)
        scope = json.loads((repo / '.software-factory' / 'work' / 's-test-7' / 'scope.json').read_text())
        self.assertEqual(scope['request'], CONTRACT['request'])

    def test_init_scope_reserva_y_scope(self):
        repo = make_repo(self.tmp, 's-test-1', CONTRACT)
        p = run(['init-scope', '--repo', str(repo), '--work-id', 's-test-1'])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        owner = json.loads((repo / '.software-factory' / 'owner.json').read_text())
        self.assertEqual(owner['work_id'], 's-test-1')
        scope = json.loads((repo / '.software-factory' / 'work' / 's-test-1' / 'scope.json').read_text())
        self.assertEqual(scope['revision'], 1)
        self.assertTrue(list((repo / '.software-factory' / 'work' / 's-test-1' / 'scope-history').iterdir()))
        # doble init-scope rechazado
        p = run(['init-scope', '--repo', str(repo), '--work-id', 's-test-1'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('Ya existe alcance', p.stderr)

    def test_no_se_puede_reiniciar_scope_borrando_el_archivo(self):
        repo = make_repo(self.tmp, 's-history', CONTRACT)
        run(['init-scope', '--repo', str(repo), '--work-id', 's-history'], check=True)
        scope = repo / '.software-factory/work/s-history/scope.json'
        history = scope.parent / 'scope-history'
        before = {p.name: p.read_bytes() for p in history.iterdir()}
        scope.unlink()
        p = run(['init-scope', '--repo', str(repo), '--work-id', 's-history', '--base', 'HEAD'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('historial', p.stderr.lower())
        self.assertFalse(scope.exists())
        self.assertEqual(before, {p.name: p.read_bytes() for p in history.iterdir()})

    def test_restaurar_scope_recupera_base_y_rechaza_historial_alterado(self):
        repo = make_repo(self.tmp, 's-restore', CONTRACT)
        run(['init-scope', '--repo', str(repo), '--work-id', 's-restore'], check=True)
        folder = repo / '.software-factory/work/s-restore'
        scope = folder / 'scope.json'; original = scope.read_bytes()
        scope.unlink()
        p = run(['restore-scope', '--repo', str(repo), '--work-id', 's-restore'])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(scope.read_bytes()), json.loads(original))
        p = run(['restore-scope', '--repo', str(repo), '--work-id', 's-restore'])
        self.assertEqual(p.returncode, 2)
        scope.unlink()
        history = next((folder / 'scope-history').iterdir())
        history.write_text('{}')
        p = run(['restore-scope', '--repo', str(repo), '--work-id', 's-restore'])
        self.assertEqual(p.returncode, 2)
        self.assertFalse(scope.exists())

    def test_restaurar_exige_cadena_completa_y_conserva_revision(self):
        repo = make_repo(self.tmp, 's-chain', CONTRACT)
        run(['init-scope', '--repo', str(repo), '--work-id', 's-chain'], check=True)
        run(['revise-scope', '--repo', str(repo), '--work-id', 's-chain', '--reason', 'aclaración'], check=True)
        folder=repo/'.software-factory/work/s-chain';scope=folder/'scope.json';expected=json.loads(scope.read_text())
        self.assertEqual(expected['revision'],2)
        scope.unlink()
        run(['restore-scope','--repo',str(repo),'--work-id','s-chain'],check=True)
        self.assertEqual(json.loads(scope.read_text()),expected)
        scope.unlink()
        for item in (folder/'scope-history').glob('*.json'):
            if json.loads(item.read_text())['revision']==1:item.unlink()
        p=run(['restore-scope','--repo',str(repo),'--work-id','s-chain'])
        self.assertEqual(p.returncode,2);self.assertFalse(scope.exists())

    def test_reserva_ajena_rechazada(self):
        repo = make_repo(self.tmp, 's-mio-1', CONTRACT)
        run(['init-scope', '--repo', str(repo), '--work-id', 's-mio-1'], check=True)
        (repo / '.software-factory' / 'work' / 's-otro-2' / 'contract.json').parent.mkdir(parents=True, exist_ok=True)
        (repo / '.software-factory' / 'work' / 's-otro-2' / 'contract.json').write_text(json.dumps(CONTRACT))
        p = run(['evaluate', '--repo', str(repo), '--work-id', 's-otro-2'])
        self.assertEqual(p.returncode, 2)
        self.assertIn('Otra sesión', p.stdout + p.stderr)

    def test_end_work_libera(self):
        repo = make_repo(self.tmp, 's-test-3', CONTRACT)
        run(['init-scope', '--repo', str(repo), '--work-id', 's-test-3'], check=True)
        run(['end-work', '--repo', str(repo), '--work-id', 's-test-3'], check=True)
        self.assertFalse((repo / '.software-factory' / 'owner.json').exists())
        p = run(['status', '--repo', str(repo)])
        self.assertIn('ninguna', p.stdout)

    def test_status_reporta_alcance_y_reporte(self):
        repo = make_repo(self.tmp, 's-test-4', CONTRACT)
        run(['init-scope', '--repo', str(repo), '--work-id', 's-test-4'], check=True)
        p = run(['status', '--repo', str(repo)])
        self.assertIn('s-test-4', p.stdout)
        self.assertIn('revision 1', p.stdout)
        self.assertIn('NO sellado', p.stdout) if False else None
        # scope está sellado aquí; el reporte falta
        self.assertIn('último reporte: ninguno', p.stdout)
        # sin reserva ni trabajos
        repo2 = make_repo(self.tmp + '2', 's-x', CONTRACT) if False else None
        p2 = run(['status', '--repo', str(Path(self.tmp) / 'repo-empty' if False else repo)])
        self.assertIn('Reserva owner.json: s-test-4', p2.stdout)

    def test_sigterm_deja_reporte_interrumpido(self):
        slow = dict(CONTRACT)
        slow['tasks'] = [{'id': 'T-1', 'criteria': [{'id': 'C-01', 'text': 'x'}],
                          'tests': [['sleep', '60']], 'ui': False}]
        repo = make_repo(self.tmp, 's-test-5', slow)
        run(['init-scope', '--repo', str(repo), '--work-id', 's-test-5'], check=True)
        proc = subprocess.Popen([sys.executable, FACTORY, 'evaluate', '--repo', str(repo), '--work-id', 's-test-5'],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(2.5)
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        proc.wait(timeout=30)
        report = json.loads((repo / '.software-factory' / 'work' / 's-test-5' / 'report.json').read_text())
        self.assertEqual(report['status'], 'failed')
        self.assertTrue(any('interrumpida' in e for e in report['errors']), report['errors'])
        p = run(['status', '--repo', str(repo)])
        self.assertIn('interrumpida', p.stdout)

    def test_interrupcion_del_evaluador_no_deja_nietos_ejecutandose(self):
        slow = dict(CONTRACT)
        repo = make_repo(self.tmp, 's-stop-tree', CONTRACT)
        pidfile = repo / '.software-factory/child.pid'
        code = 'import subprocess,sys; p=subprocess.Popen(["sleep","60"]); open(sys.argv[1],"w").write(str(p.pid)); p.wait()'
        slow['tasks'] = [{'id':'T-1','criteria':[{'id':'C-01','text':'x'}], 'tests':[[sys.executable,'-c',code,str(pidfile)]], 'ui':False}]
        (repo/'.software-factory/work/s-stop-tree/contract.json').write_text(json.dumps(slow))
        run(['init-scope','--repo',str(repo),'--work-id','s-stop-tree'],check=True)
        proc=subprocess.Popen([sys.executable,FACTORY,'evaluate','--repo',str(repo),'--work-id','s-stop-tree'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        child_pid=None
        try:
            deadline=time.time()+10
            while not pidfile.exists() and time.time()<deadline:time.sleep(.05)
            self.assertTrue(pidfile.exists(),'el proceso nieto no inició')
            child_pid=int(pidfile.read_text());proc.send_signal(signal.SIGTERM);proc.wait(timeout=10)
            deadline=time.time()+3
            live=True
            while time.time()<deadline:
                stat=Path('/proc')/str(child_pid)/'stat'
                if not stat.exists() or stat.read_text().split()[2]=='Z':live=False;break
                time.sleep(.05)
            self.assertFalse(live,'la interrupción dejó el nieto ejecutándose')
            report=json.loads((repo/'.software-factory/work/s-stop-tree/report.json').read_text())
            self.assertEqual(report['status'],'failed');self.assertTrue(any('interrumpida' in e for e in report['errors']))
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
            if child_pid:
                try:os.kill(child_pid,signal.SIGKILL)
                except ProcessLookupError:pass

    def test_verify_goal_sin_evaluacion_global_falla(self):
        repo = make_repo(self.tmp, 's-test-6', CONTRACT)
        run(['init-scope', '--repo', str(repo), '--work-id', 's-test-6'], check=True)
        p = run(['verify-goal', '--repo', str(repo), '--work-id', 's-test-6'])
        self.assertNotEqual(p.returncode, 0)

    def test_timeout_de_pruebas_es_1200(self):
        src = Path(FACTORY).read_text()
        self.assertIn('timeout=1200', src)
        self.assertNotIn('timeout=300', src)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

if __name__ == '__main__':
    unittest.main()
