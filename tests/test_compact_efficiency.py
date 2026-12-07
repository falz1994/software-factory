import copy,importlib.util,json,os,unittest
from pathlib import Path
from unittest.mock import patch
from test_factory_cli import CONTRACT, make_repo, run
import tempfile
spec=importlib.util.spec_from_file_location('factory_compact',Path(__file__).resolve().parents[1]/'factory.py');f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
class Response:
 status_code=200
 def __init__(self,verdict):self.verdict=verdict
 def json(self):return {'model':f.MODEL,'usage':{'opencode':{'billing_source':'go'},'prompt_tokens':10,'completion_tokens':2},'choices':[{'message':{'content':json.dumps(self.verdict)}}]}
def verdict(blocking,passed=True):
 return {'verdict':'pass' if passed else 'fail','score':9,'blocking':blocking,'checks':[{'id':'C-01','status':'pass' if passed else 'fail','evidence':'evidencia'}]}
class Focused(unittest.TestCase):
 def test_focused_integral_aprueba_y_cuenta_aclaracion(self):
  c=copy.deepcopy(CONTRACT);c['tasks'][0]['review_profile']='focused'
  with tempfile.TemporaryDirectory() as tmp:
   repo=make_repo(tmp,'s-focus',c);run(['init-scope','--repo',str(repo),'--work-id','s-focus'],check=True)
   f.WORK_ID.set('s-focus')
   os.environ['FACTORY_SPLIT_JUDGES']='1';self.addCleanup(os.environ.pop,'FACTORY_SPLIT_JUDGES',None)
   def post(*args,**kwargs):
    messages=kwargs['json']['messages'];text=messages[1]['content']
    criteria=json.loads(text.split('CRITERIOS: ',1)[1].split('\n',1)[0])
    checks=[{'id':x['id'],'status':'pass','evidence':'evidencia'} for x in criteria]
    note=['observación'] if 'ROL: tests' in text and len(messages)==2 else []
    return Response({'verdict':'pass','score':9,'blocking':note,'checks':checks})
   try:
    with patch.object(f,'api_key',return_value='test'),patch('requests.post',side_effect=post) as calls:
     self.assertEqual(f.evaluate(repo,True),0);self.assertEqual(calls.call_count,4)
    self.assertEqual(f.verify(repo,True),[])
    with patch('builtins.print') as out:f.usage_cmd(repo)
    usage=json.loads(out.call_args.args[0]);self.assertEqual(usage['judges_by_model'][f.MODEL]['calls'],4)
   finally:f.WORK_ID.set(None)
 def test_roles_reducidos_y_compatibilidad(self):
  t=copy.deepcopy(CONTRACT['tasks'][0]);self.assertEqual(f.expected_roles(t),['tests','quality','requirements'])
  t['review_profile']='focused';self.assertEqual(f.expected_roles(t),['tests','quality']);t['ui']=True;self.assertEqual(f.expected_roles(t),['tests','quality','visual'])
 def test_aclaracion_no_repite_otros_jueces_y_cuenta_uso(self):
  responses=[Response(verdict(['nota informativa'])),Response(verdict([]))]
  with patch.object(f,'api_key',return_value='test'),patch('requests.post',side_effect=responses) as post:
   result=f.call_judge('tests',CONTRACT['tasks'][0],'objetivo',[],'diff',[])
  self.assertEqual(post.call_count,2);self.assertEqual(result['errors'],[]);self.assertEqual(result['usage']['prompt_tokens'],20);self.assertEqual(result['clarification']['initial_verdict']['blocking'],['nota informativa'])
 def test_aclaracion_no_elimina_bloqueo_real(self):
  responses=[Response(verdict(['problema real'])),Response(verdict(['problema real'],False))]
  with patch.object(f,'api_key',return_value='test'),patch('requests.post',side_effect=responses):
   result=f.call_judge('tests',CONTRACT['tasks'][0],'objetivo',[],'diff',[])
  self.assertTrue(result['errors']);self.assertEqual(result['verdict']['blocking'],['problema real'])
 def test_limite_de_tokens_no_lanza_aclaracion_extra(self):
  with patch.dict(os.environ,{'FACTORY_MAX_JUDGE_TOKENS':'100'}),patch.object(f,'api_key',return_value='test'),patch('requests.post',return_value=Response(verdict(['nota']))) as post:
   result=f.call_judge('tests',CONTRACT['tasks'][0],'objetivo',[],'diff',[])
  self.assertEqual(post.call_count,1);self.assertTrue(result['errors'])
 def test_aclaracion_recicla_bloqueo_con_criterio_inventado(self):
  # Lección P363 (2026-12-05): un juez de quality aprobó C-01..C-06 pero bloqueó
  # con SEC-01, un criterio que no existe en el contrato; la entrega quemó un
  # rechazo. Ahora es aclaración de formato: el mismo juez re-decide.
  inventado={'verdict':'pass','score':9,'blocking':['SEC-01'],'checks':[{'id':'C-01','status':'pass','evidence':'evidencia'},{'id':'SEC-01','status':'fail','evidence':'criterio inventado'}]}
  limpio={'verdict':'pass','score':9,'blocking':[],'checks':[{'id':'C-01','status':'pass','evidence':'evidencia'}]}
  with patch.object(f,'api_key',return_value='test'),patch('requests.post',side_effect=[Response(inventado),Response(limpio)]) as post:
   result=f.call_judge('tests',CONTRACT['tasks'][0],'objetivo',[],'diff',[])
  self.assertEqual(post.call_count,2);self.assertEqual(result['errors'],[]);self.assertEqual(result['verdict']['blocking'],[])
  self.assertEqual(result['clarification']['initial_verdict']['blocking'],['SEC-01'])
  self.assertIn('criterios ajenos al contrato (SEC-01)',post.call_args_list[1].kwargs['json']['messages'][-1]['content'])
 def test_bloqueo_con_criterio_inventado_puede_volverse_fail_real(self):
  inventado={'verdict':'pass','score':9,'blocking':['SEC-01'],'checks':[{'id':'C-01','status':'pass','evidence':'evidencia'},{'id':'SEC-01','status':'fail','evidence':'criterio inventado'}]}
  riguroso={'verdict':'fail','score':3,'blocking':['C-01'],'checks':[{'id':'C-01','status':'fail','evidence':'riesgo real apoyado en el contrato'}]}
  with patch.object(f,'api_key',return_value='test'),patch('requests.post',side_effect=[Response(inventado),Response(riguroso)]):
   result=f.call_judge('tests',CONTRACT['tasks'][0],'objetivo',[],'diff',[])
  self.assertTrue(result['errors']);self.assertEqual(result['verdict']['blocking'],['C-01'])
 def test_bloqueo_con_criterio_valido_no_se_recicla(self):
  # Un bloqueo apoyado en criterios del contrato es fallo de fondo, no formato.
  real={'verdict':'pass','score':9,'blocking':['C-01'],'checks':[{'id':'C-01','status':'fail','evidence':'riesgo real'}]}
  with patch.object(f,'api_key',return_value='test'),patch('requests.post',return_value=Response(real)) as post:
   result=f.call_judge('tests',CONTRACT['tasks'][0],'objetivo',[],'diff',[])
  self.assertEqual(post.call_count,1);self.assertTrue(result['errors'])
