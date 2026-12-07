"""Verifica ahorro sin perder cobertura ni aprobar evidencia obsoleta."""
import copy
import os
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from test_factory_cli import CONTRACT, make_repo, run

spec = importlib.util.spec_from_file_location('factory7', Path(__file__).resolve().parents[1] / 'factory.py')
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)

class Efficiency(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
  self.repo=make_repo(self.tmp.name,'s-v7',copy.deepcopy(CONTRACT))
  os.environ['FACTORY_SPLIT_JUDGES']='1'  # modo legado por rol para estas pruebas de contabilidad
  f.WORK_ID.set('s-v7'); self.addCleanup(f.WORK_ID.set,None)
  run(['init-scope','--repo',str(self.repo),'--work-id','s-v7'],check=True)

 def test_reparto_exige_cobertura_exacta_y_preserva_diff_global(self):
  (self.repo/'a.txt').write_text('cambio-uno\n')
  (self.repo/'b.txt').write_text('cambio-dos\n')
  c={'tasks':[{'id':'uno','review_paths':['a.txt']},{'id':'dos','review_paths':['b.txt']}]}
  full=f.change_evidence(self.repo,'HEAD')
  scoped=f.task_change_evidence(self.repo,'HEAD',c,full)
  self.assertIn('cambio-uno',scoped[0]);self.assertNotIn('cambio-dos',scoped[0])
  self.assertIn('cambio-dos',scoped[1]);self.assertIn('cambio-uno',full);self.assertIn('cambio-dos',full)
  with patch.dict('os.environ',{'FACTORY_MAX_EVIDENCE_CHARS':'0'}):
   self.assertLess(f.show_estimate(c,full,scoped)['projected_diff_chars'], f.show_estimate(c,full)['projected_diff_chars'])
  c['tasks'][1]['review_paths']=['a.txt']
  with self.assertRaisesRegex(f.FactoryError,'más de una'):f.task_change_evidence(self.repo,'HEAD',c,full)
  c['tasks'][1]['review_paths']=['missing.txt']
  with self.assertRaisesRegex(f.FactoryError,'sin asignar'):f.task_change_evidence(self.repo,'HEAD',c,full)
  del c['tasks'][1]['review_paths']
  with self.assertRaisesRegex(f.FactoryError,'Todas'):f.task_change_evidence(self.repo,'HEAD',c,full)

 def test_captura_no_rastreada_se_excluye_pero_binario_rastreado_se_asigna(self):
  (self.repo/'a.txt').write_text('hola cambio\n')
  shot=self.repo/'proof.png';shot.write_bytes(b'\x89PNG')
  c={'tasks':[{'id':'uno','review_paths':['a.txt'],'ui':True,'screenshots':['proof.png']}]}
  full=f.change_evidence(self.repo,'HEAD',excluded={'proof.png'})
  self.assertEqual(len(f.task_change_evidence(self.repo,'HEAD',c,full)),1)
  import subprocess
  subprocess.run(['git','add','proof.png'],cwd=self.repo,check=True)
  full=f.change_evidence(self.repo,'HEAD',excluded={'proof.png'})
  with self.assertRaisesRegex(f.FactoryError,'proof.png'):f.task_change_evidence(self.repo,'HEAD',c,full)

 def test_evaluacion_por_unidad_con_objetivo_global_y_revocacion(self):
  c=copy.deepcopy(CONTRACT);first=c['tasks'][0];first['review_paths']=['a.txt']
  second=copy.deepcopy(first);second['id']='unidad-2';second['review_paths']=['b.txt']
  second['tests']=[['python3','-c','pass']];c['tasks'].append(second)
  f.contract_path(self.repo).write_text(json.dumps(c))
  run(['revise-scope','--repo',str(self.repo),'--work-id','s-v7','--reason','prueba de unidades'],check=True)
  (self.repo/'a.txt').write_text('hola cambio-uno\n');(self.repo/'b.txt').write_text('cambio-dos\n')
  seen=[]
  def judge(role,task,objective,tests,changes,shots):
   seen.append((role,task['id'],changes))
   checks=[{'id':x['id'],'status':'pass','evidence':'comprobado'} for x in f.role_criteria(task,role)]
   return {'role':role,'provider':f.PROVIDER,'endpoint':f.ENDPOINT,'requested_model':f.MODEL,'reported_model':f.MODEL,'billing_source':'go','errors':[],'verdict':{'verdict':'pass','score':9,'blocking':[],'checks':checks}}
  with patch.object(f,'call_judge',side_effect=judge):self.assertEqual(f.evaluate(self.repo,True),0)
  for role,task,evidence in seen:
   if role=='goal':self.assertIn('cambio-uno',evidence);self.assertIn('cambio-dos',evidence)
   elif task=='T-1':self.assertIn('cambio-uno',evidence);self.assertNotIn('cambio-dos',evidence)
   else:self.assertIn('cambio-dos',evidence);self.assertNotIn('cambio-uno',evidence)
  self.assertEqual(f.verify(self.repo,True),[])
  (self.repo/'b.txt').write_text('cambio-posterior\n')
  self.assertTrue(any('código cambió' in x for x in f.verify(self.repo,True)))

 def test_evaluacion_real_con_proveedor_simulado_y_contabilidad(self):
  class Response:
   status_code=200
   def __init__(self,payload):self.payload=payload
   def json(self):
    text=self.payload['messages'][1]['content']
    criteria=json.loads(text.split('CRITERIOS: ',1)[1].split('\n',1)[0])
    checks=[{'id':x['id'],'status':'pass','evidence':'prueba verificada'} for x in criteria]
    return {'model':f.MODEL,'usage':{'opencode':{'billing_source':'go'},'prompt_tokens':10,'completion_tokens':2,'prompt_tokens_details':{'cached_tokens':4}},'choices':[{'message':{'content':json.dumps({'verdict':'pass','score':9,'blocking':[],'checks':checks})}}]}
  def post(*args,**kwargs):return Response(kwargs['json'])
  with patch.object(f,'api_key',return_value='fake'),patch('requests.post',side_effect=post) as calls:
   self.assertEqual(f.evaluate(self.repo,True),0);self.assertEqual(calls.call_count,4)
  self.assertEqual(f.verify(self.repo,True),[])
  report=json.loads((f.control_dir(self.repo)/'report.json').read_text())
  self.assertEqual(report['judge_token_budget']['used'],48)
  with patch('builtins.print') as out:self.assertEqual(f.usage_cmd(self.repo),0)
  totals=json.loads(out.call_args.args[0])['judges_by_model'][f.MODEL]
  self.assertEqual(totals,{'calls':4,'input':40,'output':8,'cached':16})

 def test_archivos_no_rastreables_o_invalidos_fallan_cerrados(self):
  samples=[('bad.go',b'\x00\x01'),('bad.md',b'\xff\xfe'),('unknown.csv',b'texto')]
  for name,content in samples:
   path=self.repo/name;path.write_bytes(content)
   with self.subTest(name=name):
    with self.assertRaisesRegex(f.FactoryError,'Archivo nuevo no revisable'):f.change_evidence(self.repo,'HEAD')
   path.unlink()
  link=self.repo/'link.py';link.symlink_to(self.repo/'a.txt')
  with self.assertRaisesRegex(f.FactoryError,'Archivo nuevo no revisable'):f.change_evidence(self.repo,'HEAD')

 def test_archivo_nuevo_binario_no_puede_quedar_fuera_de_revision(self):
  (self.repo/'unreviewed.bin').write_bytes(b'\x00\x01')
  with patch.object(f,'run_tests') as tests,patch.object(f,'call_judge') as judge:
   self.assertEqual(f.evaluate(self.repo,True),1);tests.assert_not_called();judge.assert_not_called()
  report=json.loads((f.control_dir(self.repo)/'report.json').read_text())
  self.assertIn('Archivo nuevo no revisable',report['errors'][0])

 def test_cambio_durante_revision_invalida_el_pase(self):
  def judge(role,task,objective,tests,changes,shots):
   if role=='quality':(self.repo/'a.txt').write_text('cambio concurrente')
   return {'role':role,'provider':f.PROVIDER,'endpoint':f.ENDPOINT,'requested_model':f.MODEL,'reported_model':f.MODEL,'billing_source':'go','errors':[],'verdict':{'verdict':'pass','score':9,'blocking':[],'checks':[{'id':c['id'],'status':'pass','evidence':'evidencia'} for c in f.role_criteria(task,role)]}}
  with patch.object(f,'call_judge',side_effect=judge):self.assertEqual(f.evaluate(self.repo,True),1)
  r=json.loads((f.control_dir(self.repo)/'report.json').read_text())
  self.assertEqual(r['status'],'failed');self.assertTrue(any('código cambió durante' in x.lower() for x in r['errors']))
  self.assertTrue(f.verify(self.repo,True))

 def test_prueba_que_modifica_codigo_bloquea_antes_de_jueces(self):
  c=copy.deepcopy(CONTRACT);c['tasks'][0]['tests']=[['python3','-c',"open('a.txt','w').write('mutado')"]]
  f.contract_path(self.repo).write_text(json.dumps(c))
  run(['revise-scope','--repo',str(self.repo),'--work-id','s-v7','--reason','probar mutación'],check=True)
  with patch.object(f,'call_judge') as judge:self.assertEqual(f.evaluate(self.repo,True),1);judge.assert_not_called()
  r=json.loads((f.control_dir(self.repo)/'report.json').read_text())
  self.assertTrue(any('modificaron archivos' in x for x in r['errors']))

 def test_http_local_completo_guarda_evidencia_sin_credenciales(self):
  from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
  import threading
  seen=[]
  class Handler(BaseHTTPRequestHandler):
   def log_message(self,*args):pass
   def do_POST(self):
    payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
    seen.append(payload);text=payload['messages'][1]['content']
    criteria=json.loads(text.split('CRITERIOS: ',1)[1].split('\n',1)[0])
    verdict={'verdict':'pass','score':9,'blocking':[],'checks':[{'id':c['id'],'status':'pass','evidence':'evidencia'} for c in criteria]}
    response={'model':f.MODEL,'usage':{'opencode':{'billing_source':'go'},'prompt_tokens':10,'completion_tokens':2},'choices':[{'message':{'content':json.dumps(verdict)}}]}
    raw=json.dumps(response).encode();self.send_response(200);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
  server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
  worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
  self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
  endpoint='http://127.0.0.1:'+str(server.server_address[1])+'/mock'
  with patch.object(f,'ENDPOINT',endpoint),patch.dict('os.environ',{'CMD_API_KEY':'secret-test-value'}):
   self.assertEqual(f.evaluate(self.repo,True),0);self.assertEqual(f.verify(self.repo,True),[])
  self.assertEqual(len(seen),4)
  report=json.loads((f.control_dir(self.repo)/'report.json').read_text())
  folder=f.control_dir(self.repo)/'runs'/report['run_id']
  for path in folder.glob('*-request.json'):
   self.assertNotIn('secret-test-value',path.read_text())

 def test_proveedor_y_veredicto_invalidos_nunca_aprueban(self):
  class Response:
   def __init__(self,status=200,model=None,billing='go',content='{}'):
    self.status_code=status;self.model=model or f.MODEL;self.billing=billing;self.content=content
   def json(self):
    return {'model':self.model,'usage':{'prompt_tokens':10,'completion_tokens':1,'opencode':{'billing_source':self.billing}},'choices':[{'message':{'content':self.content}}]}
  scenarios=[Response(status=429),Response(model='otro-modelo'),Response(content='no es json')]
  for response in scenarios:
   with self.subTest(status=response.status_code,model=response.model,billing=response.billing,content=response.content):
    with patch.object(f,'api_key',return_value='fake'),patch('requests.post',return_value=response) as call:
     self.assertEqual(f.evaluate(self.repo,True),1);self.assertEqual(call.call_count,1)
    report=json.loads((f.control_dir(self.repo)/'report.json').read_text())
    self.assertEqual(report['status'],'failed');self.assertTrue(f.verify(self.repo,True))

 def test_ruta_juez_por_command_code_atiende_modelo_y_facturacion(self):
  # v32: los jueces corren por Command Code, que no emite billing_source de
  # OpenCode; la atestacion de ruta es el modelo devuelto por el proveedor.
  self.assertIn(f.PROVIDER,('commandcode','opencode-go'))
  data={'model':f.MODEL,'usage':{'prompt_tokens':10,'completion_tokens':2},'choices':[{'message':{'content':'{}'}}]}
  self.assertEqual(f.observed_billing(data),'commandcode' if f.PROVIDER=='commandcode' else 'unknown')
  self.assertIn(f.observed_billing(data),f.ATTESTED_BILLING)
  class Response:
   status_code=200
   def json(self):return {'model':f.MODEL,'usage':{'prompt_tokens':10,'completion_tokens':2},'choices':[{'message':{'content':json.dumps({'verdict':'pass','score':9,'blocking':[],'checks':[{'id':'C-01','status':'pass','evidence':'ev'}]})}}]}
  with patch.object(f,'api_key',return_value='fake'),patch('requests.post',return_value=Response()):
   result=f.call_judge('tests',{'id':'T-1','criteria':[{'id':'C-01','text':'x'}],'tests':[['true']]},'obj',[],'diff',[])
  self.assertEqual(result['billing_source'],f.observed_billing(Response().json()))
  self.assertEqual(result['reported_model'],f.MODEL)
 def test_carril_juez_invalido_falla_cerrado(self):
  with patch.object(f,'LANE_FILE',Path(self.tmp.name)/'lane-no-existe.json'):
   with patch.dict('os.environ',{'FACTORY_JUDGE_MODEL':'modelo/inventado'}):
    with self.assertRaises(f.FactoryError):f.judge_model()
   for carril in f.JUDGE_MODELS:
    with patch.dict('os.environ',{'FACTORY_JUDGE_MODEL':carril}):self.assertEqual(f.judge_model(),carril)
 def test_cambio_de_carril_juez_persiste_y_entorno_gana(self):
  # v32.1: `factory.py judge` fija el carril en el archivo sin editar codigo;
  # FACTORY_JUDGE_PROVIDER/MODEL del entorno ganan sobre el archivo por corrida.
  lane=Path(self.tmp.name)/'lane.json'
  with patch.object(f,'LANE_FILE',lane),patch.dict('os.environ',{'FACTORY_JUDGE_PROVIDER':'','FACTORY_JUDGE_MODEL':''}):
   f.judge_cmd('opencode-go','')
   self.assertEqual(f.judge_provider(),'opencode-go');self.assertEqual(f.judge_model(),'glm-5.3-flash')
   f.judge_cmd('commandcode','deepseek/deepseek-v4.1-flash')
   self.assertEqual(f.judge_provider(),'commandcode');self.assertEqual(f.judge_model(),'deepseek/deepseek-v4.1-flash')
   with self.assertRaises(f.FactoryError):f.judge_cmd('proveedor-inventado','')
   with self.assertRaises(f.FactoryError):f.judge_cmd('commandcode','glm-5.3-flash')
   lane.unlink()
   self.assertEqual(f.judge_provider(),'commandcode');self.assertEqual(f.judge_model(),'z-ai/glm-5.3-flash')
  with patch.object(f,'LANE_FILE',Path(self.tmp.name)/'otro.json'),patch.dict('os.environ',{'FACTORY_JUDGE_PROVIDER':'opencode-go'}):
   self.assertEqual(f.judge_provider(),'opencode-go')
 def test_presupuesto_bloquea_antes_de_pruebas_y_jueces(self):
  (self.repo/'a.txt').write_text('cambio\n')
  with patch.dict('os.environ',{'FACTORY_MAX_EVIDENCE_CHARS':'1'}), patch.object(f,'run_tests') as tests, patch.object(f,'call_judge') as judge:
   self.assertEqual(f.evaluate(self.repo,True),1)
   tests.assert_not_called();judge.assert_not_called()
  report=json.loads((f.control_dir(self.repo)/'report.json').read_text())
  self.assertIn('Presupuesto de evidencia excedido',report['errors'][0])

 def test_presupuesto_real_detiene_jueces_y_conserva_consumo(self):
  def judge(role,task,objective,tests,changes,shots):
   checks=[{'id':x['id'],'status':'pass','evidence':'verificado'} for x in f.role_criteria(task,role)]
   return {'role':role,'provider':f.PROVIDER,'endpoint':f.ENDPOINT,'requested_model':f.MODEL,'reported_model':f.MODEL,'billing_source':'go','usage':{'opencode':{'billing_source':'go'},'prompt_tokens':8,'completion_tokens':3},'errors':[],'verdict':{'verdict':'pass','score':9,'blocking':[],'checks':checks}}
  with patch.dict('os.environ',{'FACTORY_MAX_JUDGE_TOKENS':'5'}),patch.object(f,'call_judge',side_effect=judge) as call:
   self.assertEqual(f.evaluate(self.repo,True),1);self.assertEqual(call.call_count,1)
  report=json.loads((f.control_dir(self.repo)/'report.json').read_text())
  self.assertEqual(report['judge_token_budget'],{'limit':5,'used':11})
  self.assertIn('Presupuesto real',report['errors'][0]);self.assertEqual(len(report['tasks'][0]['judges']),1)
  self.assertTrue(f.verify(self.repo,True))

 def test_usage_admite_reserva_liberada_y_suma_reportes_sin_inventar(self):
  f.end_work(self.repo)
  runs=f.control_dir(self.repo)/'runs';(runs/'a').mkdir(parents=True);(runs/'interrumpido').mkdir()
  judge={'reported_model':'glm-5.3-flash','usage':{'opencode':{'billing_source':'go'},'prompt_tokens':20,'completion_tokens':3,'prompt_tokens_details':{'cached_tokens':7}}}
  (runs/'a'/'report.json').write_text(json.dumps({'tasks':[{'judges':[judge]}]}))
  with patch('builtins.print') as out:self.assertEqual(f.usage_cmd(self.repo),0)
  result=json.loads(out.call_args.args[0]);self.assertEqual(result['runs_without_report'],1)
  self.assertEqual(result['judges_by_model']['glm-5.3-flash'],{'calls':1,'input':20,'output':3,'cached':7})
  other=self.repo/'.software-factory/work/s-v7-next/runs/b';other.mkdir(parents=True)
  (other/'report.json').write_text(json.dumps({'tasks':[{'judges':[judge]}]}))
  unrelated=self.repo/'.software-factory/work/otra/runs/c';unrelated.mkdir(parents=True)
  (unrelated/'report.json').write_text(json.dumps({'tasks':[{'judges':[judge]}]}))
  with patch('builtins.print') as out:self.assertEqual(f.usage_cmd(self.repo,'s-v7'),0)
  result=json.loads(out.call_args.args[0]);self.assertEqual(result['work_count'],2)
  self.assertEqual(result['judges_by_model']['glm-5.3-flash']['input'],40)

if __name__=='__main__':unittest.main()
