"""v33: el material del juez escala con diffs grandes — presupuesto de diff,
timeout configurable y diagnóstico honesto. Lección de mapa-paridad-total
(4 evaluaciones sin veredicto ante un diff de ~341k caracteres)."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('factory_v33', Path(__file__).resolve().parents[1] / 'factory.py')
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)

class V33(unittest.TestCase):
 def test_timeout_valida_rango_y_lee_entorno(self):
  self.assertEqual(f.judge_timeout(),120)
  with patch.dict(os.environ,{'FACTORY_JUDGE_TIMEOUT':'480'}):self.assertEqual(f.judge_timeout(),480)
  for bad in ('29','1201','lento'):
   with patch.dict(os.environ,{'FACTORY_JUDGE_TIMEOUT':bad}),self.assertRaisesRegex(f.FactoryError,'FACTORY_JUDGE_TIMEOUT'):f.judge_timeout()

 def test_diff_limit_valida_rango_y_lee_entorno(self):
  self.assertEqual(f.judge_diff_limit(),60000)
  with patch.dict(os.environ,{'FACTORY_JUDGE_DIFF_LIMIT':'9000'}):self.assertEqual(f.judge_diff_limit(),9000)
  for bad in ('1999','350001','mucho'):
   with patch.dict(os.environ,{'FACTORY_JUDGE_DIFF_LIMIT':bad}),self.assertRaisesRegex(f.FactoryError,'FACTORY_JUDGE_DIFF_LIMIT'):f.judge_diff_limit()

 def test_diff_budget_deja_intacto_el_material_pequeno(self):
  data='diff --git a/a.txt b/a.txt\nindex 000..111\n+x\n-y\n'
  self.assertEqual(f.diff_budget(data,60000),data)
  self.assertEqual(f.diff_budget(data),data)

 def test_diff_budget_trunca_a_fin_de_linea_con_conteos_y_archivos(self):
  data=('diff --git a/grande.txt b/grande.txt\nindex 000..111\n'
        '+'+'x'*70000+'\n'+'-'+'z'*200+'\n'
        'diff --git a/otro.txt b/otro.txt\n+ultima\n')
  out=f.diff_budget(data,60000)
  self.assertLess(len(out),61000)
  self.assertIn('[TRUNCADO: se muestran',out)
  self.assertIn('de '+str(len(data))+' caracteres',out)
  self.assertIn('archivos del diff completo: grande.txt, otro.txt',out)
  self.assertIn('No supongas el contenido omitido',out)
  # el corte cae a fin de línea: el marcador abre su propia línea
  marker_at=out.index('[TRUNCADO')
  self.assertEqual(out[marker_at-1],'\n')
  # el material completo conserva más líneas de las visibles y el marcador lo declara
  self.assertIn('2 líneas añadidas',out);self.assertIn('1 eliminadas',out)

 def test_fingerprint_incluye_el_presupuesto_de_diff(self):
  self.assertEqual(f.judge_fingerprint()['diff_limit'],60000)
  with patch.dict(os.environ,{'FACTORY_JUDGE_DIFF_LIMIT':'9000'}):
   self.assertEqual(f.judge_fingerprint()['diff_limit'],9000)

 def test_readtimeout_reporta_la_causa_y_los_knobs(self):
  import requests
  with patch.dict(os.environ,{'FACTORY_JUDGE_TIMEOUT':'480'}):
   with patch('requests.post',side_effect=requests.ReadTimeout('read timed out')),patch.object(f,'api_key',return_value='fake'):
    with self.assertRaises(f.JudgeError) as ctx:f.request_judge({'model':f.MODEL,'max_tokens':100},'tests')
  self.assertEqual(ctx.exception.kind,'provider_error')
  self.assertIn('excedió el timeout de 480 s',str(ctx.exception))
  self.assertIn('FACTORY_JUDGE_TIMEOUT',str(ctx.exception));self.assertIn('FACTORY_JUDGE_DIFF_LIMIT',str(ctx.exception))
  self.assertIn('No se usa un proveedor alternativo',str(ctx.exception))

 def test_output_limit_nombra_los_tres_knobs(self):
  resp=SimpleNamespace(status_code=200,json=lambda:{'model':f.MODEL,'usage':{'prompt_tokens':10,'completion_tokens':3000},'choices':[{'finish_reason':'length','message':{'content':'razonando...'}}]})
  with patch('requests.post',return_value=resp),patch.object(f,'api_key',return_value='fake'):
   with self.assertRaises(f.JudgeError) as ctx:f.request_judge({'model':f.MODEL,'max_tokens':3000},'tests')
  self.assertEqual(ctx.exception.kind,'output_limit')
  self.assertIn('No se aumenta el límite automáticamente',str(ctx.exception))
  self.assertIn('FACTORY_JUDGE_MAX_OUTPUT_TOKENS',str(ctx.exception))
  self.assertIn('FACTORY_JUDGE_DIFF_LIMIT',str(ctx.exception));self.assertIn('factory.py judge',str(ctx.exception))

 def verdict_payload(self):
  criteria=[{'id':'C-1','text':'ok'}]
  checks=[{'id':'C-1','status':'pass','evidence':'verificado'}]
  return {'model':f.MODEL,'usage':{'opencode':{'billing_source':'go'},'prompt_tokens':5,'completion_tokens':5},'choices':[{'finish_reason':'stop','message':{'content':json.dumps({'verdict':'pass','score':9,'blocking':[],'checks':checks})}}]}

 def judge_through_post(self,changes,capture):
  def post(*args,**kw):
   capture.append(kw['json']['messages'][1]['content'])
   return SimpleNamespace(status_code=200,json=lambda:self.verdict_payload())
  task={'id':'T-1','criteria':[{'id':'C-1','text':'ok'}]}
  with patch('requests.post',side_effect=post),patch.object(f,'api_key',return_value='fake'):
   f.call_judge('tests',task,'objetivo',[],changes,[])
  return capture[0]

 def test_call_judge_recibe_el_diff_presupuestado(self):
  big='diff --git a/x.txt b/x.txt\nindex 000..111\n'+'+'+'y'*70000+'\n'
  with patch.dict(os.environ,{'FACTORY_JUDGE_DIFF_LIMIT':'5000'}):
   content=self.judge_through_post(big,[])
  self.assertIn('[TRUNCADO',content);self.assertIn('x.txt',content)
  self.assertIn('de '+str(len(big))+' caracteres',content)
  self.assertNotIn('y'*1000,content)  # el cuerpo del diff grande no viaja entero

 def test_call_judge_mantiene_el_diff_completo_bajo_el_tope(self):
  small='diff --git a/a.txt b/a.txt\n+cambio visible\n'
  content=self.judge_through_post(small,[])
  self.assertNotIn('[TRUNCADO',content);self.assertIn('+cambio visible',content)

 def test_call_judge_combined_presupuesta_el_diff(self):
  big='diff --git a/x.txt b/x.txt\nindex 000..111\n'+'+'+'y'*70000+'\n'
  capture=[]
  def post(*args,**kw):
   capture.append(kw['json']['messages'][1]['content'])
   body=self.verdict_payload();body['choices'][0]['message']['content']=json.dumps({'tests':{'verdict':'pass','score':9,'blocking':[],'checks':[{'id':'C-1','status':'pass','evidence':'verificado'}]},'quality':{'verdict':'pass','score':9,'blocking':[],'checks':[{'id':'C-1','status':'pass','evidence':'verificado'}]}})
   return SimpleNamespace(status_code=200,json=lambda:body)
  task={'id':'T-1','criteria':[{'id':'C-1','text':'ok'}],'review_profile':'focused'}
  with patch.dict(os.environ,{'FACTORY_JUDGE_DIFF_LIMIT':'5000'}):
   with patch('requests.post',side_effect=post),patch.object(f,'api_key',return_value='fake'):
    out=f.call_judge_combined(['tests','quality'],task,'objetivo',[],big,[])
  self.assertEqual([r['role'] for r in out],['tests','quality'])
  self.assertIn('[TRUNCADO',capture[0]);self.assertIn('x.txt',capture[0])

 def test_judge_cmd_muestra_timeout_y_tope_de_diff(self):
  with patch.dict(os.environ,{'CMD_API_KEY':'x'}),contextlib.redirect_stdout(io.StringIO()) as out:
   self.assertEqual(f.judge_cmd(),0)
  text=out.getvalue()
  self.assertIn('Timeout        : 120 s',text);self.assertIn('FACTORY_JUDGE_TIMEOUT',text)
  self.assertIn('Tope de diff   : 60000',text);self.assertIn('FACTORY_JUDGE_DIFF_LIMIT',text)


 def test_call_judge_goal_mantiene_las_revisiones_con_diff_grande(self):
  # v33.2 (lección del cierre del mapa 2026-12-06): el material del goal lleva
  # las revisiones por rol PRIMERO y viaja sin recorte de diff (lo acota
  # MAX_GOAL_EVIDENCE_CHARS); con un diff que supera el presupuesto, las
  # revisiones por rol —la evidencia por criterio que la rúbrica del goal
  # contrasta— ya no quedan fuera del material. El juez de contenido sigue
  # recortado por diff_budget (test_call_judge_recibe_el_diff_presupuestado).
  big='diff --git a/x.txt b/x.txt\nindex 000..111\n'+'+'+'y'*70000+'\n'
  revisiones=json.dumps([{'id':'T-1','tests':[{'suite':'marketSeed','passed':32}],'judges':[{'role':'tests','verdict':{'verdict':'pass','score':9}}]}])
  material='REVISIONES POR ROL: '+revisiones+'\n'+big
  capture=[]
  def post(*args,**kw):
   capture.append(kw['json']['messages'][1]['content'])
   return SimpleNamespace(status_code=200,json=lambda:self.verdict_payload())
  task={'id':'T-1','criteria':[{'id':'C-1','text':'ok'}]}
  with patch.dict(os.environ,{'FACTORY_JUDGE_DIFF_LIMIT':'5000'}):
   with patch('requests.post',side_effect=post),patch.object(f,'api_key',return_value='fake'):
    raw_token=f.RAW_EVIDENCE.set(True)
    try:f.call_judge('goal',task,'objetivo',[],material,[])
    finally:f.RAW_EVIDENCE.reset(raw_token)
  contenido=capture[0]
  self.assertIn('REVISIONES POR ROL',contenido)
  self.assertIn('marketSeed',contenido)
  self.assertNotIn('[TRUNCADO',contenido)
  self.assertIn('y'*1000,contenido)  # el diff grande sí viaja entero en el goal


 def test_raw_evidence_flag_solo_cambia_el_goal(self):
  # la bandera es de contexto: por defecto el material va presupuestado.
  big='diff --git a/x.txt b/x.txt\nindex 000..111\n'+'+'+'y'*70000+'\n'
  with patch.dict(os.environ,{'FACTORY_JUDGE_DIFF_LIMIT':'5000'}):
   self.assertFalse(f.RAW_EVIDENCE.get())
   truncado=self.judge_through_post(big,[])
   self.assertIn('[TRUNCADO',truncado)

if __name__=='__main__':unittest.main()