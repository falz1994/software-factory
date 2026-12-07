"""La revisión de cambios grandes falla cerrada sobre el material completo y
entrega al juez un extracto presupuestado y marcado del diff (v33)."""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('factory_large', Path(__file__).resolve().parents[1] / 'factory.py')
factory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(factory)

class LargeEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True)
        subprocess.run(['git', '-C', str(self.repo), 'config', 'user.email', 'test@example.invalid'], check=True)
        subprocess.run(['git', '-C', str(self.repo), 'config', 'user.name', 'test'], check=True)
        (self.repo / 'large.txt').write_text('base\n')
        subprocess.run(['git', '-C', str(self.repo), 'add', 'large.txt'], check=True)
        subprocess.run(['git', '-C', str(self.repo), 'commit', '-qm', 'base'], check=True)

    def test_entrega_al_juez_el_diff_grande_presupuestado_y_marcado(self):
        content = 'begin-marker\n' + ('example data line\n' * 16000) + 'end-marker\n'
        (self.repo / 'large.txt').write_text(content)
        evidence = factory.change_evidence(self.repo, 'HEAD')
        self.assertGreater(len(evidence), 260000)
        self.assertIn('+begin-marker\n', evidence)
        self.assertIn('+end-marker\n', evidence)
        self.assertNotIn('[TRUNCADO]', evidence)
        class Reply:
            status_code = 200
            def json(self):
                return {'model': factory.MODEL, 'usage': {'opencode': {'billing_source': 'go'}}, 'choices': [{'message': {'content': '{"verdict":"pass","score":10,"blocking":[],"checks":[{"id":"C-1","status":"pass","evidence":"tested"}]}'}}]}
        task = {'id': 'T-1', 'criteria': [{'id': 'C-1', 'text': 'check'}]}
        with patch.object(factory, 'api_key', return_value='test'), patch('requests.post', return_value=Reply()) as post:
            result = factory.call_judge('quality', task, 'objective', [], evidence, [])
        self.assertFalse(result['errors'])
        sent = post.call_args.kwargs['json']['messages'][1]['content']
        # v33: el material del juez se presupuesta — el diff grande llega recortado
        # a fin de línea con el marcador honesto, no entero.
        self.assertNotIn(evidence, sent)
        self.assertIn('[TRUNCADO: se muestran', sent)
        self.assertIn('de ' + str(len(evidence)) + ' caracteres', sent)
        self.assertIn('archivos del diff completo: large.txt', sent)
        self.assertIn('No supongas el contenido omitido', sent)
        self.assertIn('+begin-marker\n', sent)
        self.assertNotIn('+end-marker', sent)

    def test_limite_se_comprueba_antes_de_ejecutar_pruebas(self):
        control = self.repo / '.software-factory'
        control.mkdir()
        (control / 'contract.json').write_text('{}')
        contract = {'tasks': [{'id': 'T-1'}]}
        scope = {'base_head': 'HEAD'}
        with patch.object(factory, 'evaluation_contract', return_value=(contract, scope)), \
             patch.object(factory, 'change_evidence', side_effect=factory.FactoryError('diff demasiado grande')), \
             patch.object(factory, 'run_tests') as run_tests:
            self.assertEqual(factory.evaluate_locked(self.repo, True), 1)
        run_tests.assert_not_called()
        self.assertIn('diff demasiado grande', (control / 'report.json').read_text())

    def test_fallo_archiva_salida_completa_y_detiene_pruebas(self):
        archive = self.repo / 'logs'
        archive.mkdir()
        token = factory.AUDIT_DIR.set(archive)
        self.addCleanup(factory.AUDIT_DIR.reset, token)
        code = "import sys; print('FIRST'); print('x'*20000); print('LAST FAILURE'); sys.exit(1)"
        task = {'tests': [[sys.executable, '-c', code], [sys.executable, '-c', "open('should-not-run','w').write('x')"]]}
        results = factory.run_tests(self.repo, task)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['exit_code'], 1)
        self.assertIn('FIRST', results[0]['stdout'])
        self.assertIn('LAST FAILURE', results[0]['stdout'])
        self.assertLessEqual(len(results[0]['stdout']), 10000)
        log = (archive / results[0]['stdout_archive']['path']).read_text()
        self.assertIn('x'*20000, log)
        self.assertIn('LAST FAILURE', log)
        self.assertFalse((self.repo / 'should-not-run').exists())

    def test_rechaza_diff_por_encima_del_limite_sin_truncar(self):
        (self.repo / 'large.txt').write_text('x' * (factory.MAX_CHANGE_CHARS + 1))
        with self.assertRaisesRegex(factory.FactoryError, 'No se envía evidencia truncada'):
            factory.change_evidence(self.repo, 'HEAD')

if __name__ == '__main__':
    unittest.main()
