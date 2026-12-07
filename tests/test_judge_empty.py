import importlib.util
from pathlib import Path
import unittest
spec=importlib.util.spec_from_file_location('factory_empty',Path(__file__).resolve().parents[1]/'factory.py')
f=importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)
class EmptyVerdict(unittest.TestCase):
 def test_empty_content_fails_with_actionable_error(self):
  for value in (None,'','   ',[],42):
   with self.subTest(value=value),self.assertRaisesRegex(f.FactoryError,'contenido vacío'):
    f.parse_response(value)
 def test_valid_json_still_parses(self):
  self.assertEqual(f.parse_response('{"verdict":"fail"}'),{'verdict':'fail'})
