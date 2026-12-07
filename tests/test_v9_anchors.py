"""Tests v9 del preset: anclas de nota en los jueces (1) y huella del juez
(judge_fingerprint) en cada reporte (2) — calibración de jueces.

Uso: python3 -m unittest tests.test_v9_anchors -q   (desde el directorio del preset)
"""
import copy
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from test_factory_cli import CONTRACT, make_repo, run

import importlib.util
spec = importlib.util.spec_from_file_location('factory9', os.path.join(os.path.dirname(__file__), '..', 'factory.py'))
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)


class R:
    status_code = 200
    def __init__(self, content):
        self.content = content
    def json(self):
        return {'model': f.MODEL, 'usage': {'opencode': {'billing_source': 'go'}, 'prompt_tokens': 1, 'completion_tokens': 1},
                'choices': [{'message': {'content': self.content}}]}


def fail_verdict():
    return json.dumps({'verdict': 'fail', 'score': 5, 'blocking': ['x'], 'checks': []})


def combined_fail_verdict(roles):
    return json.dumps({role: {'verdict': 'fail', 'score': 5, 'blocking': ['x'], 'checks': []} for role in roles})


class AnclasDeNota(unittest.TestCase):
    def setUp(self):
        self.task = {'id': 'T-1', 'criteria': CONTRACT['tasks'][0]['criteria']}

    def capture_payload(self, fn, *args, content=None):
        with patch('requests.post', return_value=R(content or fail_verdict())) as post, patch.object(f, 'api_key', return_value='fake'):
            fn(*args)
            return post.call_args.kwargs['json']['messages'][1]['content']

    def test_anclas_en_juez_por_rol(self):
        text = self.capture_payload(f.call_judge, 'tests', self.task, 'objetivo', [], 'cambios', [])
        self.assertIn('DECISIÓN: aprueba solo si todos los criterios', text)
        self.assertIn('score es opcional e informativa', text)

    def test_anclas_en_juez_combinado(self):
        text = self.capture_payload(f.call_judge_combined, ['tests', 'quality'], self.task, 'objetivo', [], 'cambios', [],
                                    content=combined_fail_verdict(['tests', 'quality']))
        self.assertIn('DECISIÓN: aprueba solo si todos los criterios', text)
        self.assertIn('no reemplazan evidencia', text)

    def test_anclas_no_cambian_el_rango_valido(self):
        # V18 decide por criterios; una nota menor a ocho no invalida evidencia completa.
        v = {'verdict': 'pass', 'score': 8, 'blocking': [],
             'checks': [{'id': 'C-01', 'status': 'pass', 'evidence': 'evidencia'}]}
        self.assertEqual(f.validate_verdict(v, self.task['criteria']), [])
        v['score'] = 7
        self.assertEqual(f.validate_verdict(v, self.task['criteria']), [])

    def test_verbosidad_penalizada_en_visual_y_creative(self):
        self.assertIn('El largo o el acabado estético no puntúan por sí solos', f.RUBRICS['visual'])
        self.assertIn('La extensión o el acabado no puntúan por sí solos', f.RUBRICS['creative'])


class HuellaDelJuez(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.repo = make_repo(self.tmp.name, 's-v9', copy.deepcopy(CONTRACT))
        os.environ['FACTORY_SPLIT_JUDGES'] = '1'; self.addCleanup(os.environ.pop, 'FACTORY_SPLIT_JUDGES')
        f.WORK_ID.set('s-v9'); self.addCleanup(f.WORK_ID.set, None)
        run(['init-scope', '--repo', str(self.repo), '--work-id', 's-v9'], check=True)

    def test_reporte_incluye_huella(self):
        def judge(role, task, objective, tests, changes, shots):
            checks = [{'id': x['id'], 'status': 'pass', 'evidence': 'evidencia'} for x in f.role_criteria(task, role)]
            return {'role': role, 'provider': f.PROVIDER, 'endpoint': f.ENDPOINT, 'requested_model': f.MODEL,
                    'reported_model': f.MODEL, 'billing_source': 'go', 'errors': [],
                    'verdict': {'verdict': 'pass', 'score': 8, 'blocking': [], 'checks': checks}}
        with patch.object(f, 'call_judge', side_effect=judge):
            self.assertEqual(f.evaluate(self.repo, True), 0)
        report = json.loads((f.control_dir(self.repo) / 'report.json').read_text())
        fp = report['judge_fingerprint']
        self.assertEqual(fp['provider'], f.PROVIDER)
        self.assertEqual(fp['model'], f.MODEL)
        self.assertRegex(fp['rubric_hash'], r'^[0-9a-f]{32}$')
        self.assertRegex(fp['anchors_hash'], r'^[0-9a-f]{32}$')
        self.assertEqual(f.verify(self.repo, True), [])

    def test_huella_cambia_si_cambia_la_rubrica(self):
        base = f.judge_fingerprint()['rubric_hash']
        f._fingerprint_cache = None
        try:
            original = f.RUBRICS['visual']
            f.RUBRICS['visual'] = original + ' cambio de prueba'
            self.assertNotEqual(f.judge_fingerprint()['rubric_hash'], base)
        finally:
            f.RUBRICS['visual'] = original
            f._fingerprint_cache = None
        self.assertEqual(f.judge_fingerprint()['rubric_hash'], base)


if __name__ == '__main__':
    unittest.main()
