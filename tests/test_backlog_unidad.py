import copy
import json
import tempfile
import unittest
from test_factory_cli import CONTRACT,make_repo,run

class BacklogUnit(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
 def contract(self,ids):
  c=copy.deepcopy(CONTRACT);task=c['tasks'][0];c['tasks']=[]
  for ident in ids:
   t=copy.deepcopy(task);t['id']=ident;c['tasks'].append(t)
  return c
 def test_rechaza_dos_pendientes_antes_de_reservar(self):
  repo=make_repo(self.tmp.name,'s-cola',self.contract(['T-76','T-77']))
  result=run(['init-scope','--repo',str(repo),'--work-id','s-cola'])
  self.assertNotEqual(result.returncode,0);self.assertIn('un pendiente T-',result.stderr)
  self.assertFalse((repo/'.software-factory/owner.json').exists())
 def test_permite_subtareas_de_un_pendiente(self):
  repo=make_repo(self.tmp.name,'s-cola',self.contract(['T-77-dominio','T-77-ui']))
  run(['init-scope','--repo',str(repo),'--work-id','s-cola'],check=True)
 def test_no_agregar_otro_pendiente_al_revisar(self):
  repo=make_repo(self.tmp.name,'s-cola',self.contract(['T-76']))
  run(['init-scope','--repo',str(repo),'--work-id','s-cola'],check=True)
  path=repo/'.software-factory/work/s-cola/contract.json';path.write_text(json.dumps(self.contract(['T-76','T-77'])))
  result=run(['revise-scope','--repo',str(repo),'--work-id','s-cola','--reason','prueba'])
  self.assertNotEqual(result.returncode,0);self.assertIn('un pendiente T-',result.stderr)
