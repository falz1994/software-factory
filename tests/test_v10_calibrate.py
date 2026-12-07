"""Tests v10 del preset: calibración de jueces (factory.py calibrate) — set de
etiquetas, comparación contra veredictos guardados, re-juzgamiento con
presupuesto y guardas de validación.

Uso: python3 -m unittest tests.test_v10_calibrate -q   (desde el directorio del preset)
"""
import copy
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from test_factory_cli import CONTRACT, make_repo, run

import importlib.util
spec = importlib.util.spec_from_file_location('factory10', os.path.join(os.path.dirname(__file__), '..', 'factory.py'))
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)

RUN_ID = '20261120T000000-' + 'a' * 32


def make_work_with_run(repo, work_id, judges, status='passed'):
    work = repo / '.software-factory' / 'work' / work_id
    run_dir = work / 'runs' / RUN_ID
    run_dir.mkdir(parents=True)
    report = {'version': 1, 'status': status, 'run_id': RUN_ID, 'mode': 'global',
              'tasks': [{'id': 'T-1', 'tests': [{'argv': ['true'], 'exit_code': 0}], 'judges': judges, 'capture': []}]}
    (run_dir / 'report.json').write_text(json.dumps(report), encoding='utf-8')
    return work


def judge_row(role, verdict):
    return {'role': role, 'provider': f.PROVIDER, 'endpoint': f.ENDPOINT, 'requested_model': f.MODEL,
            'reported_model': f.MODEL, 'billing_source': 'go', 'errors': [],
            'verdict': {'verdict': verdict, 'score': 8 if verdict == 'pass' else 5, 'blocking': [], 'checks': []}}


class SeedYValidacion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = make_repo(self.tmp, 's-v10', copy.deepcopy(CONTRACT))

    def test_seed_crea_y_no_pisa(self):
        p = run(['calibrate', '--repo', str(self.repo), '--seed'])
        self.assertEqual(p.returncode, 0, p.stderr)
        data = json.loads((self.repo / '.software-factory' / 'calibration.json').read_text())
        self.assertEqual(data['version'], 1)
        self.assertEqual(data['units'], [])
        p2 = run(['calibrate', '--repo', str(self.repo), '--seed'])
        self.assertNotEqual(p2.returncode, 0)
        self.assertIn('no se pisa', p2.stderr)

    def test_etiquetas_invalidas_rechazadas(self):
        labels = self.repo / '.software-factory' / 'calibration.json'
        labels.write_text(json.dumps({'version': 1, 'units': [
            {'work_id': 's-v10', 'role': 'inventado', 'expected': 'pass'}]}))
        p = run(['calibrate', '--repo', str(self.repo)])
        self.assertEqual(p.returncode, 2)
        self.assertIn('role desconocido', p.stderr)
        labels.write_text(json.dumps({'version': 1, 'units': [
            {'work_id': 's-v10', 'role': 'tests', 'expected': 'tal vez'}]}))
        p = run(['calibrate', '--repo', str(self.repo)])
        self.assertEqual(p.returncode, 2)
        self.assertIn('pass|fail', p.stderr)
        labels.write_text(json.dumps({'version': 1, 'units': [
            {'work_id': 'inexistente', 'role': 'tests', 'expected': 'pass'}]}))
        p = run(['calibrate', '--repo', str(self.repo)])
        self.assertEqual(p.returncode, 2)
        self.assertIn('sin carpeta', p.stderr)


class ComparacionGuardada(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = make_repo(self.tmp, 's-v10c', copy.deepcopy(CONTRACT))
        make_work_with_run(self.repo, 's-v10c', [judge_row('requirements', 'fail'), judge_row('tests', 'pass')])
        self.labels = self.repo / '.software-factory' / 'calibration.json'

    def output(self, *extra):
        p = run(['calibrate', '--repo', str(self.repo), *extra])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return json.loads(p.stdout)

    def test_compara_veredictos_guardados_con_etiquetas(self):
        self.labels.write_text(json.dumps({'version': 1, 'units': [
            {'work_id': 's-v10c', 'role': 'requirements', 'expected': 'pass', 'why': 'el código estaba bien; fue un bloqueo de coordinación'},
            {'work_id': 's-v10c', 'role': 'tests', 'expected': 'pass'}]}))
        out = self.output()
        self.assertEqual(out['compared'], 2)
        req = out['by_role']['requirements']
        self.assertEqual((req['n'], req['fn']), (1, 1))  # juez dijo fail, la verdad era pass
        self.assertEqual(req['recall'], 0.0)
        self.assertEqual(out['by_role']['tests'], {'n': 1, 'tp': 1, 'fp': 0, 'fn': 0, 'tn': 0, 'precision': 1.0, 'recall': 1.0, 'agreement': 1.0})
        self.assertEqual(len(out['disagreements']), 1)
        self.assertEqual(out['disagreements'][0]['why'], 'el código estaba bien; fue un bloqueo de coordinación')

    def test_etiqueta_de_estado_global_y_faltantes(self):
        self.labels.write_text(json.dumps({'version': 1, 'units': [
            {'work_id': 's-v10c', 'role': 'run', 'expected': 'pass'},
            {'work_id': 's-v10c', 'role': 'visual', 'expected': 'pass'}]}))
        out = self.output()
        self.assertEqual(out['by_role']['run']['tp'], 1)
        self.assertEqual(len(out['missing']), 1)
        self.assertEqual(out['missing'][0]['reason'], 'missing')

    def test_run_id_especifico(self):
        self.labels.write_text(json.dumps({'version': 1, 'units': [
            {'work_id': 's-v10c', 'role': 'tests', 'expected': 'fail', 'run_id': RUN_ID}]}))
        out = self.output()
        self.assertEqual(out['by_role']['tests']['fp'], 1)  # juez pass, esperado fail
        self.labels.write_text(json.dumps({'version': 1, 'units': [
            {'work_id': 's-v10c', 'role': 'tests', 'expected': 'pass', 'run_id': '20261120T000000-' + 'b' * 32}]}))
        p = run(['calibrate', '--repo', str(self.repo)])
        self.assertEqual(p.returncode, 2)
        self.assertIn('No existe el run', p.stderr)


class Rejudge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = make_repo(self.tmp, 's-v10r', copy.deepcopy(CONTRACT))
        work = make_work_with_run(self.repo, 's-v10r', [judge_row('requirements', 'fail')], status='failed')
        run_dir = work / 'runs' / RUN_ID
        (run_dir / 'contract.json').write_text(json.dumps(copy.deepcopy(CONTRACT)), encoding='utf-8')
        (run_dir / 'scope.json').write_text(json.dumps({'version': 1, 'objective': CONTRACT['objective'], 'base_head': 'x'}), encoding='utf-8')
        (run_dir / 'changes.txt').write_text('CAMBIOS ARCHIVADOS hola', encoding='utf-8')
        (run_dir / 'T-1-changes.txt').write_text('CAMBIOS POR TAREA hola', encoding='utf-8')
        self.labels = self.repo / '.software-factory' / 'calibration.json'

    @staticmethod
    def calibrate_out(*args, **kwargs):
        with patch('builtins.print') as out:
            f.calibrate_cmd(*args, **kwargs)
            return json.loads('\n'.join(str(c.args[0]) for c in out.call_args_list if c.args))

    def test_rejuzga_con_evidencia_archivada(self):
        seen = []
        def judge(role, task, objective, tests, changes, shots):
            seen.append((role, objective, changes))
            return judge_row(role, 'pass') | {'usage': {'prompt_tokens': 10, 'completion_tokens': 2}}
        self.labels.write_text(json.dumps({'version': 1, 'units': [
            {'work_id': 's-v10r', 'role': 'requirements', 'expected': 'pass'}]}))
        with patch.object(f, 'call_judge', side_effect=judge):
            out = self.calibrate_out(self.repo, None, True, False)
        self.assertEqual(out['rejudged'], 1)
        self.assertEqual(out['judge_tokens'], 12)
        self.assertEqual((seen[0][0], seen[0][1]), ('requirements', CONTRACT['objective']))
        self.assertIn('CAMBIOS POR TAREA hola', seen[0][2])
        req = out['by_role']['requirements']
        self.assertEqual((req['tp'], req['agreement']), (1, 1.0))  # el juez actual pasa, la verdad era pass

    def test_presupuesto_detiene_calibracion(self):
        def judge(role, task, objective, tests, changes, shots):
            row = judge_row(role, 'pass');row['usage'] = {'prompt_tokens': 10, 'completion_tokens': 2}
            return row
        self.labels.write_text(json.dumps({'version': 1, 'units': [
            {'work_id': 's-v10r', 'role': 'requirements', 'expected': 'pass'}]}))
        env = dict(os.environ, FACTORY_MAX_JUDGE_TOKENS='1')
        with patch.object(f, 'call_judge', side_effect=judge), patch.dict('os.environ', env, clear=False):
            with self.assertRaisesRegex(f.FactoryError, 'Presupuesto de calibración'):
                f.calibrate_cmd(self.repo, None, True, False)

    def test_rejudge_ignora_roles_visuales(self):
        make_work_with_run(self.repo, 's-v10r-v', [judge_row('visual', 'pass')])
        self.labels.write_text(json.dumps({'version': 1, 'units': [
            {'work_id': 's-v10r-v', 'role': 'visual', 'expected': 'pass'}]}))
        def judge(*args, **kwargs):
            raise AssertionError('no debe llamar al modelo para roles visuales')
        with patch.object(f, 'call_judge', side_effect=judge):
            out = self.calibrate_out(self.repo, None, True, False)
        self.assertEqual(out['rejudged'], 0)
        self.assertEqual(out['by_role']['visual']['tp'], 1)


if __name__ == '__main__':
    unittest.main()
