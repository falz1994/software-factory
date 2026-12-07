import assert from 'node:assert/strict'
import {mkdtempSync,mkdirSync,readFileSync,writeFileSync,rmSync,symlinkSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {fileURLToPath} from 'node:url'
import {apply,bridge} from '../factory-orchestrator-v8.js'
import {teamGuardReason} from '../factory-team-guard-v1.js'
import {workerBinding} from '../factory-team-runtime-v2.js'
import {workPrefix,root,cwdOf} from '../factory-runtime-v6.js'
import {writeReason as preservationWrite} from '../factory-stop-guard-v13.js'
const repo=mkdtempSync(join(tmpdir(),'factory-native-team-'))
const factory=fileURLToPath(new URL('../factory.py',import.meta.url))
const git=(...args)=>execFileSync('git',['-C',repo,...args],{stdio:'pipe'})
const actor='parent-native',definitions=new Map(),hooks=new Map(),agents=new Map(),interrupts=[],messages=[]
const guards=new Map(),jobs=new Map(),killed=[]
const makeAgent=(id,parentSession)=>{
 const a={session:{header:{cwd:repo,id,...(parentSession?{parentSession,delegationDepth:1}:{})},requestHeader:()=>undefined},options:{provider:'opencode-go',model:'selected-model'},status:'idle'}
 a.ctx={inject:(_keys,install)=>install({tools:{guard:g=>{const list=guards.get(id)||[];list.push(g);guards.set(id,list)}}})};agents.set(id,a);return a
}
const parent=makeAgent(actor)
let index=0
const ctx={
 get:name=>name==='jobs'?{list:()=>[...jobs.values()],kill:id=>{killed.push(id);jobs.get(id).status='stopping'}}:undefined,
 tools:{register:tool=>definitions.set(tool.name,tool)},
 agents:{get:id=>agents.get(id),list:()=>[...agents.values()]},
 subagents:{
  // DSH 0.2.x: startContinuable se retiró; el orquestador usa startActivation con spec plano.
  async startActivation(spec){
   assert.equal(spec.provider,'spawn');assert.equal(spec.agentOptions.model,'selected-model');assert.equal(spec.maxDepth,1);assert.equal(spec.delivery,'parent');assert.equal(spec.parent,parent)
   const state=bridge({repo,actor,action:'status'}),t=state.tasks.find(t=>t.status==='starting')
   const child=makeAgent('native-child-'+(++index),actor);child.status='running';child.label=spec.label;child.name='agent-'+index
   await pre(child)
   assert.match(teamGuardReason({agent:child,name:'bash',arguments:{command:'git status',workdir:repo}}),/sin vincular/)
   const token=spec.prompt[0].text.match(/token ([a-f0-9]+)\./)[1]
   await definitions.get('factory_progress').execute({action:'bind',task:t.id,token},{agent:child,signal:new AbortController().signal})
   // Simulate a fast child reporting a block before the parent's start result returns.
   await definitions.get('factory_progress').execute({action:'update',stage:'blocked',note:'Fixture necesita preparación'},{agent:child,signal:new AbortController().signal})
   return {childId:child.session.header.id,messageId:'initial'}
  },
  async sendMessage(sender,target,content){messages.push({sender:sender.session.header.id,target,content});return 'message-id'},
  interrupt(id){interrupts.push(id)},
  async listChildren(){return [...agents.values()].filter(a=>a.session.header.parentSession).map(a=>({kind:'child',id:a.session.header.id,mode:'continuable',activity:'running',label:a.label}))}
 },
 on:(event,callback)=>{const list=hooks.get(event)||[];list.push(callback);hooks.set(event,list)}
}
async function pre(agent,messages=[]){for(const hook of hooks.get('agent/pre-step')||[])await hook({agent,messages},async()=>{})}
const execute=(action,args={})=>definitions.get('factory_team').execute({action,...args},{agent:parent,signal:new AbortController().signal}).then(JSON.parse)
try{
 git('init','-qb','main');git('config','user.name','Test');git('config','user.email','test@example.invalid')
 writeFileSync(join(repo,'.gitignore'),'.software-factory/\n');mkdirSync(join(repo,'docs'));writeFileSync(join(repo,'docs/a.md'),'Objetivo A');writeFileSync(join(repo,'docs/b.md'),'Objetivo B');writeFileSync(join(repo,'docs/c.md'),'Objetivo C');git('add','.');git('commit','-qm','base')
 const other=makeAgent('parent-native-other'),executeAs=(owner,action,args={})=>definitions.get('factory_team').execute({action,...args},{agent:owner,signal:new AbortController().signal}).then(JSON.parse)
 apply(ctx);await pre(parent);await pre(other)
 assert.deepEqual((await execute('inspect-reservations')).reservations,[])
 assert.equal(teamGuardReason({agent:parent,name:'bash',arguments:{command:'ls -la; ls .software-factory 2>/dev/null',workdir:repo}}),undefined)
 const task=(id,path,dev_commands)=>({id,title:'Guía '+id,analysis:'Texto informativo independiente; lectores inspeccionados',write_paths:[path],read_paths:[],resources:[{name:'document:'+id,mode:'write'}],depends_on:[],dev_commands,contract:{version:1,planning_version:20,delivery_id:'doc-'+id,request:'Corregir guía '+id,objective:'Guía correcta',preservation_mode:'light',light_reason:'Texto informativo',light_paths:[path],tasks:[{id,review_profile:'focused',risk_level:'low',risk_reason:'Texto no operativo',criteria:[{id:'C1',text:'Guía presente',evidence_tests:[0]}],tests:[['test','-f',path]],ui:false}]}})
 assert.ok(teamGuardReason({agent:parent,name:'edit',arguments:{file_path:join(repo,'docs/a.md')}}),'El padre requiere ejecutor incluso para un pendiente')
 assert.ok(teamGuardReason({agent:parent,name:'bash',arguments:{command:`python3 ${factory} start-work --work-id own --name a`,workdir:repo}}))
 await assert.rejects(execute('plan',{plan:JSON.stringify({tasks:[task('X','product.ts')]})}),/documentación final/)
 await execute('plan',{plan:JSON.stringify({tasks:[task('A','docs/a.md')]})})
 await executeAs(other,'plan',{plan:JSON.stringify({tasks:[task('C','docs/c.md')]})})
 assert.equal(bridge({repo,actor,action:'status'}).tasks.length,1)
 assert.equal(bridge({repo,actor:other.session.header.id,action:'status'}).tasks[0].id,'C','Another root session reads only its own team')
 const a=await execute('start',{task:'A'})
 await assert.rejects(execute('close-reservation',{target_repo:a.repo,work_id:a.work_id,reason:'cerrar'}),/pertenece al equipo/)
 await execute('add',{plan:JSON.stringify({tasks:[task('B','docs/b.md',[['bash','-c','npm ci']])]})})
 const b=await execute('start',{task:'B'})
 assert.notEqual(a.child_id,b.child_id)
 const child=agents.get(a.child_id),binding=workerBinding(child)
 assert.equal(binding.status,'blocked');assert.equal(root(child),true);assert.equal(cwdOf(child),a.repo);assert.equal(workPrefix(child),workPrefix(parent))
 assert.ok(guards.get(child.session.header.id)?.length,'Child pre-step installs the boundary')
 // 0.2.x: el ejecutor puede escribir a su orquestador y al lead; a nadie más.
 assert.equal(teamGuardReason({agent:child,name:'send_message',arguments:{agent:'lead',message:'avance'}}),undefined)
 assert.equal(teamGuardReason({agent:child,name:'send_message',arguments:{agent:actor,message:'avance'}}),undefined)
 assert.match(teamGuardReason({agent:child,name:'send_message',arguments:{agent:'other-worker',message:'avance'}}),/solo comunica/)
 assert.ok(teamGuardReason({agent:child,name:'edit',arguments:{file_path:join(a.repo,'docs/a.md')}}),'blocked child cannot edit')
 child.status='idle';for(const hook of hooks.get('subagent/end')||[])hook({id:a.child_id,stopReason:'completed'})
 await execute('resume-task',{task:'A',reason:'Fixture preparada'})
 child.status='idle';await execute('reconcile');assert.equal(workerBinding(child).status,'interrupted')
 await execute('resume-task',{task:'A',reason:'Estado nativo reconciliado'})
 const edit=path=>({agent:child,name:'edit',arguments:{file_path:path}})
 assert.equal(teamGuardReason(edit(join(a.repo,'docs/a.md'))),undefined)
 assert.ok(teamGuardReason(edit(join(b.repo,'docs/b.md'))))
 assert.ok(teamGuardReason(edit('docs/a.md')))
 const outside=join(repo,'outside.txt');writeFileSync(outside,'unchanged');symlinkSync(outside,join(a.repo,'docs/link.md'))
 assert.match(teamGuardReason(edit(join(a.repo,'docs/link.md'))),/enlaces/)
 assert.ok(teamGuardReason({agent:child,name:'bash',arguments:{command:'git status',workdir:repo}}))
 assert.equal(teamGuardReason({agent:child,name:'bash',arguments:{command:'git status',workdir:a.repo}}),undefined)
 assert.ok(teamGuardReason({agent:child,name:'bash',arguments:{command:'python3 -c "open(\'x\',\'w\').write(\'bad\')"',workdir:a.repo}}))
 assert.ok(teamGuardReason({agent:child,name:'bash',arguments:{command:'git push origin main',workdir:a.repo}}))
 // Regresión v31.1 (línea 119): un dev_command declarado como ["bash","-c","<orden>"] debe poder
 // invocarse con la orden completa entre comillas; la forma sin comillas sigue recibiendo la instrucción.
 const childB=agents.get(b.child_id)
 childB.status='idle';for(const hook of hooks.get('subagent/end')||[])hook({id:b.child_id,stopReason:'completed'})
 await execute('resume-task',{task:'B',reason:'Fixture de dev_commands lista'})
 assert.equal(teamGuardReason({agent:childB,name:'bash',arguments:{command:'bash -c "npm ci"',workdir:b.repo}}),undefined,'dev_command entre comillas debe ejecutar')
 assert.match(teamGuardReason({agent:childB,name:'bash',arguments:{command:'bash -c npm ci',workdir:b.repo}}),/sin comillas/)
 assert.match(teamGuardReason({agent:childB,name:'bash',arguments:{command:'npm ci',workdir:b.repo}}),/no declarado/)
 const cli=`python3 ${factory} preflight --repo '${a.repo}' --work-id ${a.work_id}`
 assert.equal(teamGuardReason({agent:child,name:'bash',arguments:{command:cli,workdir:a.repo}}),undefined)
 assert.ok(teamGuardReason({agent:child,name:'bash',arguments:{command:cli.replace(a.work_id,b.work_id),workdir:a.repo}}))
 assert.ok(teamGuardReason({agent:parent,name:'edit',arguments:{file_path:join(a.repo,'docs/a.md')}}))
 assert.ok(teamGuardReason({agent:parent,name:'bash',arguments:{command:'git commit -am wrong',workdir:a.repo}}))
 assert.ok(teamGuardReason({agent:parent,name:'subagent',arguments:{prompt:'bypass reservations'}}))
 // Existing preservation guard must apply to bound workers too.
 const control=join(a.repo,'.software-factory/work',a.work_id)
 writeFileSync(join(control,'scope.json'),JSON.stringify({planning_version:20,preservation_mode:'required',baseline_setup_paths:[]}))
 assert.match(preservationWrite(edit(join(a.repo,'docs/a.md'))),/baseline/)
 rmSync(join(control,'scope.json'));rmSync(join(a.repo,'docs/link.md'))
 // Reproduce a verifier waiting while another stage releases its OS lock.
 const python=`import sys
sys.path.insert(0, ${JSON.stringify(fileURLToPath(new URL('..',import.meta.url)))})
import factory_verification as v
from pathlib import Path
with v.slot(Path(sys.argv[3]),sys.argv[4]):
 try:
  with v.slot(Path(sys.argv[1]),sys.argv[2]): pass
 except RuntimeError: pass
`
 execFileSync('python3',['-B','-c',python,a.repo,a.work_id,b.repo,b.work_id])
 bridge({repo,actor,action:'progress',task:'A',stage:'blocked',note:'Espera turno FIFO'})
 bridge({repo,actor,action:'settled',child:a.child_id,reason:'completed'})
 child.status='idle'
 const beforeWake=messages.filter(m=>m.target===a.child_id).length
 for(let retry=0;retry<30&&bridge({repo,actor,action:'status'}).tasks.find(t=>t.id==='A').status!=='working';retry++)await new Promise(resolve=>setTimeout(resolve,30))
 assert.equal(bridge({repo,actor,action:'status'}).tasks.find(t=>t.id==='A').status,'working','Release event resumes the same idle child')
 assert.equal(messages.filter(m=>m.target===a.child_id).length,beforeWake+1,'Exactly one automatic resumption')
 assert.match(messages.findLast(m=>m.target===a.child_id).content[0].text,/turno FIFO/)
 // A different subsequent blocker must not trigger an automatic retry loop.
 bridge({repo,actor,action:'progress',task:'A',stage:'blocked',note:'Problema de entorno distinto'})
 bridge({repo,actor,action:'settled',child:a.child_id,reason:'completed'})
 await pre(parent)
 assert.equal(messages.filter(m=>m.target===a.child_id).length,beforeWake+1)
 await execute('resume-task',{task:'A',reason:'Entorno corregido por el fixture'})
 for(const command of ['gh --version','gh run list --limit 5','curl -s https://example.invalid/version.json','grep -n publish_cmd /preset/factory.py'])assert.equal(teamGuardReason({agent:parent,name:'bash',arguments:{command,workdir:repo}}),undefined,command)
 const beforeIdeas=bridge({repo,actor,action:'status'})
 await pre(parent,[{source:{kind:'user'},content:[{type:'text',text:'solo anota esta nueva idea como pendiente'}]}])
 const idea=await execute('record-idea',{title:'Nueva idea',description:'Una propuesta para después',priority:'alta'})
 assert.equal(idea.execution_started,false);assert.equal(idea.idea.status,'propuesto')
 assert.equal((await execute('list-ideas')).ideas.length,1)
 const stable=tasks=>tasks.map(({seconds_since_update,...rest})=>rest)
 assert.deepEqual(stable(bridge({repo,actor,action:'status'}).tasks),stable(beforeIdeas.tasks))
 await pre(parent,[{source:{kind:'user'},content:[{type:'text',text:'dime cuantos pendientes siguen activos'}]}])
 assert.equal((await execute('status')).paused,false,'Consultar al padre no pausa ejecutores')
 assert.equal(workerBinding(child).status,'working')
 await pre(parent,[{source:{kind:'user'},content:[{type:'text',text:'continua e implementa'}]}])
 // Pause must also stop an executor resumed during integration.
 const stateFile=join(repo,'.software-factory/orchestration/sessions',createHash('sha256').update(actor).digest('hex'),'state.json')
 const integrationFixture=JSON.parse(readFileSync(stateFile,'utf8'))
 integrationFixture.tasks.find(t=>t.id==='A').status='integrating'
 integrationFixture.integration={task:'A',target_head:git('rev-parse','HEAD').toString().trim()}
 writeFileSync(stateFile,JSON.stringify(integrationFixture))
 jobs.set('bash-owned',{id:'bash-owned',ownerSession:a.child_id,status:'running'})
 jobs.set('bash-foreign',{id:'bash-foreign',ownerSession:'another-session',status:'running'})
 await assert.rejects(definitions.get('factory_progress').execute({action:'update',stage:'ready'},{agent:child,signal:new AbortController().signal}),/jobs/)
 await pre(parent,[{source:{kind:'user'},content:[{type:'text',text:'detente, para todo'}]}])
 assert.equal(bridge({repo,actor,action:'status'}).paused,true)
 assert.ok(interrupts.includes(a.child_id));assert.ok(interrupts.includes(b.child_id))
 assert.deepEqual(killed,['bash-owned']);assert.equal(jobs.get('bash-foreign').status,'running')
 assert.ok(teamGuardReason(edit(join(a.repo,'docs/a.md'))))
 assert.equal(readFileSync(outside,'utf8'),'unchanged')
 assert.ok(messages.some(m=>m.target===actor),'Relevant milestone wakes parent')
 assert.equal((await execute('status')).tasks.length,2)
 await assert.rejects(execute('resume'),/limita o detiene/)
 console.log('PASS: v29 runtime, session-scoped state, FIFO resume, ideas, pause and idle-session recovery checks')
}finally{rmSync(repo,{recursive:true,force:true})}
