import copy
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from test_factory_cli import CONTRACT, make_repo, run

spec=importlib.util.spec_from_file_location('factory8',Path(__file__).resolve().parents[1]/'factory.py')
f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)

class EvaluationEfficiency(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.repo=make_repo(self.tmp.name,'s-v8',copy.deepcopy(CONTRACT))
  os.environ['FACTORY_SPLIT_JUDGES']='1'  # modo legado por rol para estas pruebas de contabilidad
  f.WORK_ID.set('s-v8');self.addCleanup(f.WORK_ID.set,None)
  run(['init-scope','--repo',str(self.repo),'--work-id','s-v8'],check=True)
 def judge(self,fail):
  def call(role,task,objective,tests,changes,shots):
   bad=fail and role=='quality'
   return {'role':role,'provider':f.PROVIDER,'endpoint':f.ENDPOINT,'requested_model':f.MODEL,'reported_model':f.MODEL,'billing_source':'go','errors':['fallo'] if bad else [],'verdict':{'verdict':'fail' if bad else 'pass','score':5 if bad else 9,'blocking':['mismo problema'] if bad else [],'checks':[{'id':c['id'],'status':'pass','evidence':'verificado'} for c in f.role_criteria(task,role)]}}
  return call
 def test_reutiliza_solo_misma_version_y_jueces_vuelven_a_evaluar(self):
  with patch.object(f,'call_judge',side_effect=self.judge(True)),patch.object(f,'run_tests',wraps=f.run_tests) as tests:
   self.assertEqual(f.evaluate(self.repo,True),1);self.assertEqual(tests.call_count,1)
  with patch.object(f,'call_judge',side_effect=self.judge(False)) as judges,patch.object(f,'run_tests',wraps=f.run_tests) as tests:
   self.assertEqual(f.evaluate(self.repo,True),0);tests.assert_not_called();self.assertEqual(judges.call_count,4)
  report=json.loads((f.control_dir(self.repo)/'report.json').read_text())
  self.assertIn('reused_from_run',report['tasks'][0]['tests'][0]);self.assertEqual(f.verify(self.repo,True),[])
 def test_salida_archivada_alterada_obliga_a_repetir(self):
  with patch.object(f,'call_judge',side_effect=self.judge(True)):self.assertEqual(f.evaluate(self.repo,True),1)
  report=json.loads((f.control_dir(self.repo)/'report.json').read_text())
  ref=report['tasks'][0]['tests'][0]['stdout_archive']['path']
  (f.control_dir(self.repo)/'runs'/report['run_id']/ref).write_text('alterado')
  with patch.object(f,'call_judge',side_effect=self.judge(False)),patch.object(f,'run_tests',wraps=f.run_tests) as tests:
   self.assertEqual(f.evaluate(self.repo,True),0);self.assertEqual(tests.call_count,1)
 def test_codigo_cambiado_repite_pruebas(self):
  with patch.object(f,'call_judge',side_effect=self.judge(True)):self.assertEqual(f.evaluate(self.repo,True),1)
  (self.repo/'a.txt').write_text('hola cambio\n')
  with patch.object(f,'call_judge',side_effect=self.judge(False)),patch.object(f,'run_tests',wraps=f.run_tests) as tests:
   self.assertEqual(f.evaluate(self.repo,True),0);self.assertEqual(tests.call_count,1)
 def test_dos_fallos_iguales_detienen_antes_de_pruebas_y_jueces(self):
  with patch.object(f,'call_judge',side_effect=self.judge(True)):
   self.assertEqual(f.evaluate(self.repo,True),1);self.assertEqual(f.evaluate(self.repo,True),1)
  with patch.object(f,'run_tests') as tests,patch.object(f,'call_judge') as judge:
   self.assertEqual(f.evaluate(self.repo,True),1);tests.assert_not_called();judge.assert_not_called()
  report=json.loads((f.control_dir(self.repo)/'report.json').read_text());self.assertIn('Dos evaluaciones',report['errors'][0])
 def test_cancel_detiene_arbol_y_registra_interrupcion(self):
  c=copy.deepcopy(CONTRACT);pidfile=self.repo/'.software-factory/child.pid'
  code='import subprocess,sys; p=subprocess.Popen(["sleep","60"]); open(sys.argv[1],"w").write(str(p.pid)); p.wait()'
  c['tasks'][0]['tests']=[[sys.executable,'-c',code,str(pidfile)]]
  f.contract_path(self.repo).write_text(json.dumps(c));run(['revise-scope','--repo',str(self.repo),'--work-id','s-v8','--reason','prueba'],check=True)
  p=subprocess.Popen([sys.executable,str(Path(f.__file__)),'evaluate','--global','--repo',str(self.repo),'--work-id','s-v8'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  child=None
  try:
   deadline=time.time()+10
   while not pidfile.exists() and time.time()<deadline:time.sleep(.05)
   self.assertTrue(pidfile.exists());child=int(pidfile.read_text())
   run(['cancel','--repo',str(self.repo),'--work-id','s-v8'],check=True);p.wait(timeout=10)
   stat=Path('/proc')/str(child)/'stat';self.assertTrue(not stat.exists() or stat.read_text().split()[2]=='Z')
   report=json.loads((f.control_dir(self.repo)/'report.json').read_text());self.assertTrue(any('interrumpida' in e for e in report['errors']))
   self.assertNotEqual(run(['cancel','--repo',str(self.repo),'--work-id','s-v8']).returncode,0)
  finally:
   if p.poll() is None:p.kill();p.wait()
   if child:
    try:os.kill(child,signal.SIGKILL)
    except ProcessLookupError:pass
