// Integración real guard -> CLI -> informe archivado; ningún push ni API real.
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {mkdtempSync,mkdirSync,writeFileSync,readFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join,dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {execFileSync} from 'node:child_process'
import {observe} from '../factory-runtime-v6.js'
import {bashReason,writeReason} from '../factory-stop-guard-v13.js'

const root=mkdtempSync(join(tmpdir(),'factory-e2e-')),repo=join(root,'repo');mkdirSync(repo)
const factory=join(dirname(dirname(fileURLToPath(import.meta.url))),'factory.py')
const id='s-'+createHash('sha256').update('e2e-session').digest('hex').slice(0,16)+'-item'
const agent={session:{header:{cwd:repo,id:'e2e-session'}}}
const guard=command=>bashReason({agent,name:'bash',arguments:{command,workdir:repo}})
try{
 const git=(...args)=>execFileSync('git',['-C',repo,...args],{stdio:'pipe'})
 git('init','-q');git('config','user.email','test@example.invalid');git('config','user.name','test')
 writeFileSync(join(repo,'a.txt'),'hello\n');git('add','a.txt');git('commit','-qm','initial')
 const control=join(repo,'.software-factory','work',id);mkdirSync(control,{recursive:true})
 const contractPath=join(control,'contract.json')
 writeFileSync(contractPath,JSON.stringify({version:1,request:'añade una prueba',objective:'verificar ejemplo',tasks:[{id:'T1',criteria:[{id:'C1',text:'contenido presente'}],tests:[['grep','-q','hello','a.txt']],ui:false}]}))
 observe(agent,[{source:{kind:'user'},content:[{type:'text',text:'implementa el cambio'}]}])
 assert.ok(guard('git push origin master'),'sin alcance no puede publicar')
 execFileSync('python3',[factory,'init-scope','--repo',repo,'--work-id',id])
 assert.ok(guard('git push origin master'),'sin reporte no puede publicar')
 const script=join(root,'evaluate.py')
 writeFileSync(script,`import importlib.util,sys\nfrom pathlib import Path\nspec=importlib.util.spec_from_file_location('f',sys.argv[1]);f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)\nf.WORK_ID.set(sys.argv[3])\ndef judge(role,task,objective,tests,changes,shots):\n return {'role':role,'provider':f.PROVIDER,'endpoint':f.ENDPOINT,'requested_model':f.MODEL,'reported_model':f.MODEL,'billing_source':'go','errors':[],'verdict':{'verdict':'pass','score':9,'blocking':[],'checks':[{'id':x['id'],'status':'pass','evidence':'test'} for x in f.role_criteria(task,role)]}}\nf.call_judge=judge\nsys.exit(f.evaluate(Path(sys.argv[2]),True))\n`)
 // El fixture simula call_judge por rol; evita activar la ruta combinada/API.
 execFileSync('python3',[script,factory,repo,id],{stdio:'pipe',env:{...process.env,FACTORY_SPLIT_JUDGES:'1'}})
 assert.equal(guard('git push origin master'),undefined,'pase íntegro permite push autorizado')
 writeFileSync(join(repo,'a.txt'),'changed\n')
 assert.ok(guard('git push origin master'),'código modificado invalida el pase')
 writeFileSync(join(repo,'a.txt'),'hello\n')
 assert.equal(guard('git push origin master'),undefined)
 const contract=readFileSync(contractPath);writeFileSync(contractPath,contract.toString()+' ')
 assert.ok(guard('git push origin master'),'contrato modificado invalida el pase')
 writeFileSync(contractPath,contract)
 const reportPath=join(control,'report.json'),report=readFileSync(reportPath);writeFileSync(reportPath,report.toString().replace('"status": "passed"','"status": "failed"'))
 assert.ok(guard('git push origin master'),'reporte modificado bloquea push')
 writeFileSync(reportPath,report)
 const reportData=JSON.parse(report),archivePath=join(control,'runs',reportData.run_id,'report.json')
 const archived=readFileSync(archivePath);writeFileSync(archivePath,archived.toString().replace('"status": "passed"','"status": "failed"'))
 assert.ok(guard('git push origin master'),'archivo histórico alterado invalida el pase')
 writeFileSync(archivePath,archived)
 const scopePath=join(control,'scope.json'),scope=readFileSync(scopePath)
 writeFileSync(scopePath,scope.toString().replace('"revision": 1','"revision": 999'))
 assert.ok(guard('git push origin master'),'alcance sellado alterado invalida el pase')
 writeFileSync(scopePath,scope)
 assert.equal(guard('git push origin master'),undefined)
 assert.ok(writeReason({agent,name:'edit',arguments:{file_path:join(control,'scope.json')}}),'no permite editar scope sellado')
 assert.ok(guard('rm -f .software-factory/work/'+id+'/scope.json'),'no permite borrar scope sellado')
 console.log('PASS: guard, alcance, evaluación simulada y rechazo de cambios posteriores')
}finally{rmSync(root,{recursive:true,force:true})}
