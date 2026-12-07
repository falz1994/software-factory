import contextlib,hashlib,io,json,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import test_v14_reliability as base
f=base.f

class Fidelity(unittest.TestCase):
 setUp=base.V14.setUp
 git=base.V14.git
 write_contract=base.V14.write_contract
 seal=base.V14.seal
 evaluate=base.V14.evaluate
 judge=base.V14.judge
 report=base.V14.report
 def reference(self):
  p=Path(self.tmp.name)/'original.txt';p.write_text('17 zonas y 467 puntos')
  self.c['reference_fidelity']={'sources':[{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}],'items':[{'behavior':'Conservar 17 zonas y 467 puntos','task':'T-1','criterion':'C-1'}]}
  self.write_contract();return p
 def test_fails_without_reference_or_if_it_changes(self):
  p=self.reference();f.load_contract(self.repo);p.write_text('cambiado')
  with self.assertRaisesRegex(f.FactoryError,'Cambió la fuente'):f.load_contract(self.repo)
  p.unlink()
  with self.assertRaisesRegex(f.FactoryError,'inaccesible'):f.load_contract(self.repo)
 def test_inventory_must_reference_real_criterion(self):
  self.reference();self.c['reference_fidelity']['items'][0]['criterion']='NO';self.write_contract()
  with self.assertRaisesRegex(f.FactoryError,'sin criterio'):f.load_contract(self.repo)
 def test_review_includes_fidelity_and_rejection_blocks(self):
  self.reference();self.seal();seen=[];old=self.judge
  def judge(role,task,obj,results,changes,shots):
   result=old(role,task,obj,results,changes,shots)
   if role=='tests':
    self.assertIn('467 puntos',changes);seen.append(True)
    for c in result['verdict']['checks']:
     if c['id']=='FACTORY_REFERENCE_FIDELITY':c['status']='unknown'
    result['errors']=f.validate_verdict(result['verdict'],f.role_criteria(task,role))
   return result
  self.judge=judge;self.assertEqual(self.evaluate(),1);self.assertTrue(seen)
 def test_reference_change_invalidates_approval(self):
  p=self.reference();self.seal();self.assertEqual(self.evaluate(),0);self.assertEqual(f.verify(self.repo,True),[])
  p.write_text('alterado');self.assertTrue(f.verify(self.repo,True))

class Phases(unittest.TestCase):
 def test_usage_marked_by_time_and_model_preserves_unknown(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);raw=root/'s.jsonl';z=root/'session.zst';marks=root/'marks.jsonl';script=Path(__file__).resolve().parents[1]/'factory-phase.py'
   events=[{'type':'assistant/message','time':100,'data':{'message':{'source':{'provider':'p','model':'m'}},'usage':{'inputTokens':10,'cacheReadTokens':5,'outputTokens':2}}},{'type':'assistant/message','time':300,'data':{'message':{'source':{'provider':'p','model':'m'}},'usage':{'inputTokens':20,'outputTokens':3}}}]
   raw.write_text(''.join(json.dumps(x)+'\n' for x in events));subprocess.run(['zstd','-q','-o',str(z),str(raw)],check=True)
   marks.write_text(json.dumps({'time_ms':200,'phase':'implementacion','task':'T1','session_file':str(z)})+'\n')
   out=subprocess.check_output([sys.executable,str(script),'report','--session-file',str(z),'--marks',str(marks)])
   rows={r['phase']:r for r in json.loads(out)['rows']};self.assertEqual(rows['sin_clasificar']['inputTokens'],10);self.assertEqual(rows['implementacion']['inputTokens'],20)
