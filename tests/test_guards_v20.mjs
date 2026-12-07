import assert from 'node:assert/strict'
import {mkdtempSync,mkdirSync,writeFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {execFileSync} from 'node:child_process'
import {writeReason,bashReason} from '../factory-stop-guard-v13.js'
import {workPrefix,observe} from '../factory-runtime-v6.js'
const cwd=mkdtempSync(join(tmpdir(),'factory-light-'));execFileSync('git',['-C',cwd,'init','-q'])
const agent={session:{header:{cwd,id:'session-light'}}},id=workPrefix(agent)+'work'
const work=join(cwd,'.software-factory/work',id);mkdirSync(work,{recursive:true})
writeFileSync(join(cwd,'.software-factory/owner.json'),JSON.stringify({work_id:id}))
const write=path=>writeReason({agent,name:'edit',arguments:{file_path:join(cwd,path)}})
try{
 writeFileSync(join(work,'scope.json'),JSON.stringify({planning_version:20,preservation_mode:'light',light_paths:['docs/guide.md']}))
 assert.equal(write('docs/guide.md'),undefined)
 assert.ok(write('src/main.ts'));assert.ok(write('AGENTS.md'))
 writeFileSync(join(work,'baseline.json'),JSON.stringify({status:'passed'}))
 assert.ok(write('src/main.ts'),'Una línea base anterior no amplía las rutas de light')
 rmSync(join(work,'baseline.json'))
 writeFileSync(join(work,'scope.json'),JSON.stringify({planning_version:20,preservation_mode:'required',baseline_setup_paths:['checks/custom.py']}))
 assert.equal(write('checks/custom.py'),undefined);assert.ok(write('src/main.ts'))
 assert.ok(write('.software-factory/work/'+id+'/baseline-test-revision.json'))
 assert.ok(write('.software-factory/work/'+id+'/baseline-test-revisions/id/revision.json'))
 observe(agent,[{source:{kind:'user'},content:[{type:'text',text:'detente'}]}])
 assert.ok(bashReason({agent,name:'bash',arguments:{command:'python3 factory.py revise-baseline-tests --reason ajuste --work-id '+id,workdir:cwd}}))
 console.log('PASS: guard v20, documentación limitada y revisión protegida')
}finally{rmSync(cwd,{recursive:true,force:true})}
