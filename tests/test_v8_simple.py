"""Tests v8 del preset: encadenamiento visual→texto (PF-12), reporte «en
simple» con navegación de la app (PF-10) y checklist de seguridad en la
rúbrica de quality (PF-9).

Uso: python3 -m unittest tests.test_v8_simple -q   (desde el directorio del preset)
"""
import copy
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from test_factory_cli import CONTRACT, make_repo, run

import importlib.util
spec = importlib.util.spec_from_file_location('factory8', os.path.join(os.path.dirname(__file__), '..', 'factory.py'))
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)

PLAIN = {'changes': [{'what': 'El tema ya no se pierde al recargar', 'where': 'Panel → Ajustes → Tema'}],
         'before_now': 'antes volvía al tema claro → ahora conserva el elegido',
         'verify': 'cambiá el tema y recargá la página'}


def ui_contract():
    c = copy.deepcopy(CONTRACT)
    task = c['tasks'][0]
    task['ui'] = True
    task['screenshots'] = ['proof.png']
    task['capture'] = [['python3', '-c', "import shutil;shutil.copy('a.txt','proof.png')"]]
    task['visual_criteria'] = ['C-01']
    return c


def fake_judge_factory(seen):
    def judge(role, task, objective, tests, changes, shots):
        seen.append((role, task['id'], changes))
        checks = [{'id': x['id'], 'status': 'pass', 'evidence': 'evidencia concreta'} for x in f.role_criteria(task, role)]
        verdict = {'verdict': 'pass', 'score': 9, 'blocking': [], 'checks': checks}
        if role == 'goal':verdict['plain'] = PLAIN
        return {'role': role, 'provider': f.PROVIDER, 'endpoint': f.ENDPOINT, 'requested_model': f.MODEL,
                'reported_model': f.MODEL, 'billing_source': 'go', 'errors': [], 'verdict': verdict}
    return judge


class EncadenamientoVisual(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.repo = make_repo(self.tmp.name, 's-v8', ui_contract())
        os.environ['FACTORY_SPLIT_JUDGES'] = '1'; self.addCleanup(os.environ.pop, 'FACTORY_SPLIT_JUDGES')
        f.WORK_ID.set('s-v8'); self.addCleanup(f.WORK_ID.set, None)
        run(['init-scope', '--repo', str(self.repo), '--work-id', 's-v8'], check=True)

    def test_visual_primero_y_veredicto_en_evidencia_de_texto(self):
        seen = []
        with patch.object(f, 'call_judge', side_effect=fake_judge_factory(seen)):
            self.assertEqual(f.evaluate(self.repo, True), 0)
        order = [role for role, _, _ in seen]
        self.assertEqual(order[0], 'visual')
        visual_index = order.index('visual')
        for text_role in ('tests', 'quality', 'requirements'):
            evidences = [ev for role, _, ev in seen if role == text_role]
            self.assertEqual(len(evidences), 1)
            self.assertIn('VEREDICTOS YA EMITIDOS POR JUECES VISUAL/CREATIVE', evidences[0])
        self.assertTrue(all(i > visual_index for i, r in enumerate(order) if r in ('tests', 'quality', 'requirements')))
        visual_ev = [ev for role, _, ev in seen if role == 'visual'][0]
        self.assertNotIn('VEREDICTOS YA EMITIDOS', visual_ev)
        self.assertEqual(f.verify(self.repo, True), [])

    def test_goal_recibe_las_revisiones_incluido_visual(self):
        seen = []
        with patch.object(f, 'call_judge', side_effect=fake_judge_factory(seen)):
            self.assertEqual(f.evaluate(self.repo, True), 0)
        goal_ev = [ev for role, _, ev in seen if role == 'goal'][0]
        self.assertIn('REVISIONES POR ROL', goal_ev)
        self.assertIn('visual', goal_ev)


class ReporteEnSimple(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.repo = make_repo(self.tmp.name, 's-v8-plain', ui_contract())
        os.environ['FACTORY_SPLIT_JUDGES'] = '1'; self.addCleanup(os.environ.pop, 'FACTORY_SPLIT_JUDGES')
        f.WORK_ID.set('s-v8-plain'); self.addCleanup(f.WORK_ID.set, None)
        run(['init-scope', '--repo', str(self.repo), '--work-id', 's-v8-plain'], check=True)

    def test_goal_con_plain_queda_en_reporte_y_se_imprime(self):
        seen = []
        with patch.object(f, 'call_judge', side_effect=fake_judge_factory(seen)):
            self.assertEqual(f.evaluate(self.repo, True), 0)
        report = json.loads((f.control_dir(self.repo) / 'report.json').read_text())
        self.assertEqual(report['plain'], PLAIN)
        with patch('builtins.print') as out:
            f.print_plain(report)
        printed = '\n'.join(str(c.args[0]) for c in out.call_args_list if c.args)
        self.assertIn('EN SIMPLE', printed)
        self.assertIn('Panel → Ajustes → Tema', printed)
        self.assertIn('cómo comprobarlo en 30 s', printed)
        self.assertNotIn('a.txt', printed)  # sin jerga de código ni archivos

    def test_status_muestra_el_bloque(self):
        control = f.control_dir(self.repo)
        (control / 'report.json').write_text(json.dumps({'status': 'passed', 'run_id': 'x', 'plain': PLAIN}))
        with patch('builtins.print') as out:
            self.assertEqual(f.status_cmd(self.repo), 0)
        printed = '\n'.join(str(c.args[0]) for c in out.call_args_list if c.args)
        self.assertIn('EN SIMPLE', printed)
        self.assertIn('Panel → Ajustes → Tema', printed)

    def test_sin_plain_no_imprime_nada(self):
        with patch('builtins.print') as out:
            f.print_plain({'status': 'passed'})
        self.assertEqual(out.call_count, 0)


class Rubricas(unittest.TestCase):
    def test_quality_exige_checklist_de_seguridad(self):
        rubric = f.RUBRICS['quality']
        self.assertIn('checklist de seguridad', rubric)
        self.assertIn('límite de tasa', rubric)
        self.assertIn('aislamiento', rubric)

    def test_requirements_acepta_veredictos_del_juez_visual(self):
        rubric = f.RUBRICS['requirements']
        self.assertIn('jueces visual/creative', rubric)
        self.assertIn('no los contradigas sin evidencia ejecutable', rubric)

    def test_goal_pide_lenguaje_simple_con_navegacion(self):
        rubric = f.RUBRICS['goal']
        self.assertIn('lenguaje simple', rubric)
        self.assertIn('ruta exacta de navegación', rubric)

    def test_prompt_de_goal_incluye_esquema_plain_y_el_de_texto_no(self):
        task = {'id': 'T-1', 'criteria': CONTRACT['tasks'][0]['criteria']}
        class R:
            status_code = 200
            def json(self):
                return {'model': f.MODEL, 'usage': {'opencode': {'billing_source': 'go'}, 'prompt_tokens': 1, 'completion_tokens': 1},
                        'choices': [{'message': {'content': '{"verdict":"fail","score":5,"blocking":["x"],"checks":[]}'}}]}
        with patch('requests.post', return_value=R()) as post, patch.object(f, 'api_key', return_value='fake'):
            f.call_judge('goal', task, 'objetivo', [], 'cambios', [])
            goal_payload = post.call_args.kwargs['json']
            f.call_judge('tests', task, 'objetivo', [], 'cambios', [])
            tests_payload = post.call_args.kwargs['json']
        self.assertIn('"plain"', goal_payload['messages'][1]['content'])
        self.assertNotIn('"plain"', tests_payload['messages'][1]['content'])


if __name__ == '__main__':
    unittest.main()
