import copy,importlib.util,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from test_factory_cli import CONTRACT,make_repo,run
spec=importlib.util.spec_from_file_location('factory6',Path(__file__).parents[1]/'factory.py')
f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)

def judge(role,task,objective,tests,changes,shots):
 checks=[{'id':c['id'],'status':'pass','evidence':'Evidencia simulada para prueba'} for c in f.role_criteria(task,role)]
 return dict(role=role,provider=f.PROVIDER,endpoint=f.ENDPOINT,requested_model=f.MODEL,reported_model=f.MODEL,billing_source='go',errors=[],verdict=dict(verdict='pass',score=9,blocking=[],checks=checks))

class CreativeTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.work='test-creative';c=copy.deepcopy(CONTRACT)
  t=c['tasks'][0];t.update(ui=True,visual_criteria=['C-01'],screenshots=['proof.png'],capture=[['python3','-c','from pathlib import Path;Path("proof.png").write_bytes(b"fixture");print("CAPTURE_EVIDENCE")']],creative_direction='.software-factory/work/test-creative/direction.json')
  self.contract=c;self.repo=make_repo(self.tmp.name,self.work,c)
  os.environ['FACTORY_SPLIT_JUDGES']='1'  # el mock parchea call_judge por rol
  self.brief={'director_session':'delegated-fixture','sources':[{'url':'https://www.w3.org/TR/WCAG22/','application':'Validar contraste'},{'url':'https://carbondesignsystem.com/','application':'Densidad operativa'}],'decisions':['Jerarquía consistente'],'desktop':['Tabla legible'],'mobile':['Navegación adaptada']}
  (self.repo/t['creative_direction']).write_text(json.dumps(self.brief));f.WORK_ID.set(self.work)
 def tearDown(self):f.WORK_ID.set(None);self.tmp.cleanup()
 def test_nueve_capturas_se_rechazan_antes_de_ejecutar_pruebas(self):
  t=self.contract['tasks'][0];t['screenshots']=['shot'+str(i)+'.png' for i in range(9)]
  f.contract_path(self.repo).write_text(json.dumps(self.contract))
  p=run(['init-scope','--repo',str(self.repo),'--work-id',self.work])
  self.assertEqual(p.returncode,2);self.assertIn('8 capturas',p.stderr)
  self.assertFalse(f.owner_path(self.repo).exists())

 def test_ui_menor_permite_sin_director(self):
  del self.contract['tasks'][0]['creative_direction'];f.contract_path(self.repo).write_text(json.dumps(self.contract))
  run(['init-scope','--repo',str(self.repo),'--work-id',self.work],check=True)
  self.assertTrue(f.owner_path(self.repo).exists())
 def test_six_reviews_archived_and_brief_change_invalidates(self):
  run(['init-scope','--repo',str(self.repo),'--work-id',self.work],check=True)
  with patch.object(f,'call_judge',side_effect=judge) as j:
   self.assertEqual(f.evaluate(self.repo,True),0)
   self.assertEqual([c.args[0] for c in j.call_args_list],['visual','creative','tests','quality','requirements','goal'])  # v8: visual/creative primero, su veredicto alimenta a los jueces de texto (PF-12)
   self.assertTrue(j.call_args_list[0].args[5])
   self.assertIn('BRIEF INVESTIGADO',j.call_args_list[0].args[4])
   for call in j.call_args_list[:5]:
    self.assertTrue(any('CAPTURE_EVIDENCE' in r['stdout'] for r in call.args[3]))
   self.assertIn('CAPTURE_EVIDENCE',j.call_args_list[-1].args[4])
  self.assertEqual(f.verify(self.repo,True),[])
  report=json.loads((f.control_dir(self.repo)/'report.json').read_text());self.assertIn('creative_direction',report['tasks'][0])
  path=self.repo/self.contract['tasks'][0]['creative_direction'];self.brief['mobile']=['Otro diseño'];path.write_text(json.dumps(self.brief))
  self.assertTrue(any('creativa cambiada' in e for e in f.verify(self.repo,True)))
 def test_capture_identica_se_reutiliza_sin_perder_vigencia(self):
  t=self.contract['tasks'][0];t['reuse_capture_from_tests']=True;t['tests'].append(t['capture'][0])
  f.contract_path(self.repo).write_text(json.dumps(self.contract))
  run(['init-scope','--repo',str(self.repo),'--work-id',self.work],check=True)
  original=f.run_tests
  with patch.object(f,'call_judge',side_effect=judge),patch.object(f,'run_tests',wraps=original) as tests:
   self.assertEqual(f.evaluate(self.repo,True),0)
   self.assertEqual(tests.call_count,1)
  report=json.loads((f.control_dir(self.repo)/'report.json').read_text())
  self.assertEqual(report['tasks'][0]['capture'][0]['reused_from'],'tests')
  self.assertEqual(f.verify(self.repo,True),[])
  (self.repo/'proof.png').write_bytes(b'changed')
  self.assertTrue(any('capturas cambiaron' in e for e in f.verify(self.repo,True)))

 def test_reutilizacion_rechaza_comandos_distintos(self):
  t=self.contract['tasks'][0];t['reuse_capture_from_tests']=True
  f.contract_path(self.repo).write_text(json.dumps(self.contract))
  p=run(['init-scope','--repo',str(self.repo),'--work-id',self.work])
  self.assertEqual(p.returncode,2);self.assertIn('última prueba',p.stderr)

 def test_missing_brief_never_calls_judges(self):
  run(['init-scope','--repo',str(self.repo),'--work-id',self.work],check=True)
  (self.repo/self.contract['tasks'][0]['creative_direction']).unlink()
  with patch.object(f,'call_judge') as j:self.assertEqual(f.evaluate(self.repo),1);j.assert_not_called()

 def test_creative_judge_sends_images_and_brief_via_same_provider(self):
  task=self.contract['tasks'][0]
  class Response:
   status_code=200
   def json(self):
    return {'model':f.MODEL,'usage':{'opencode':{'billing_source':'go'}},'choices':[{'message':{'content':json.dumps(judge('creative',task,'',[], '',[])['verdict'])}}]}
  shots=[{'path':'proof.png','mime':'image/png','data':b'fixture'}]
  with patch.object(f,'api_key',return_value='fake-test-key'),patch('requests.post',return_value=Response()) as post:
   result=f.call_judge('creative',task,'Objetivo',[],json.dumps(self.brief),shots)
  self.assertEqual(result['errors'],[])
  self.assertEqual(post.call_args.args[0],f.ENDPOINT)
  content=post.call_args.kwargs['json']['messages'][1]['content']
  self.assertEqual(content[-1]['type'],'image_url')
  self.assertIn('Jerarqu',content[0]['text'])

 def test_old_ui_scopes_keep_original_roles(self):
  t=copy.deepcopy(self.contract['tasks'][0]);del t['creative_direction']
  self.assertEqual(f.expected_roles(t),['tests','quality','requirements','visual'])
