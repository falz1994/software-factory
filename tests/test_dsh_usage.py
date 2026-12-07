import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT=Path(__file__).resolve().parents[1]/'dsh-usage.py'

class DshUsage(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
 def make(self,sid,parent,events):
  d=self.root/sid;d.mkdir();head={'type':'session','id':sid}
  if parent:head['parentSession']=parent
  payload='\n'.join(json.dumps(x) for x in [head,*events])+'\n'
  p=subprocess.run(['zstd','-q','-c'],input=payload.encode(),capture_output=True,check=True)
  (d/'session.v3.jsonl.zstd').write_bytes(p.stdout)
 def msg(self,model,usage):
  d={'message':{'source':{'provider':'opencode-go','model':model},'content':[{'type':'text','text':'NO IMPRIMIR ESTE TEXTO'}]}}
  if usage is not None:d['usage']=usage
  return {'type':'assistant/message','data':d}
 def test_arbol_de_agentes_y_modelos_sin_exponer_contenido(self):
  self.make('root',None,[self.msg('deepseek',{'inputTokens':10,'cacheReadTokens':100,'outputTokens':2,'totalTokens':112}),self.msg('deepseek',None)])
  self.make('child','root',[self.msg('glm',{'inputTokens':20,'cacheReadTokens':30,'outputTokens':4,'totalTokens':54})])
  self.make('grandchild','child',[self.msg('glm',{'inputTokens':5,'cacheReadTokens':7,'outputTokens':1,'totalTokens':13})])
  self.make('other',None,[self.msg('glm',{'inputTokens':999})])
  p=subprocess.run([sys.executable,str(SCRIPT),'--session-dir',str(self.root),'--session-id','root'],capture_output=True,text=True)
  self.assertEqual(p.returncode,0,p.stderr);self.assertNotIn('NO IMPRIMIR',p.stdout)
  result=json.loads(p.stdout);self.assertEqual(len(result['sessions']),3)
  models={x['model']:x for x in result['by_model']}
  self.assertEqual(models['glm']['inputTokens'],25);self.assertEqual(models['glm']['cacheReadTokens'],37)
  self.assertEqual(models['deepseek']['totalTokens'],112)
  root=next(s for s in result['sessions'] if s['session_id']=='root');self.assertEqual(root['messages_without_usage'],1)
 def test_sesion_ausente_falla(self):
  p=subprocess.run([sys.executable,str(SCRIPT),'--session-dir',str(self.root),'--session-id','missing'],capture_output=True,text=True)
  self.assertEqual(p.returncode,2);self.assertIn('no se encontró',p.stderr)

if __name__=='__main__':unittest.main()
