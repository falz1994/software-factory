import {existsSync,readFileSync,realpathSync,watch} from 'node:fs'
import {dirname,join,parse,resolve} from 'node:path'
import {createHash} from 'node:crypto'
import {createRequire} from 'node:module'
import {execFileSync} from 'node:child_process'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {teamMain,teamState,teamChild,workerBinding} from './factory-team-runtime-v2.js'
import {teamGuardReason} from './factory-team-guard-v1.js'
import {observe,modeOf} from './factory-runtime-v6.js'

function findPackageRoot(candidate) {
  if (typeof candidate !== 'string' || candidate.trim() === '') return undefined
  let current
  try {
    current = realpathSync(candidate)
  } catch {
    return undefined
  }
  const filesystemRoot = parse(current).root
  while (true) {
    const manifest = join(current, 'package.json')
    if (existsSync(manifest)) {
      try {
        if (JSON.parse(readFileSync(manifest, 'utf8')).name === '@deepseek-ai/dsh') return current
      } catch {
        // Keep walking: a neighboring invalid manifest is not the runtime.
      }
    }
    if (current === filesystemRoot) return undefined
    current = dirname(current)
  }
}

function findDshRuntimeRoot() {
  const candidates = [process.env.DSH_RUNTIME_ROOT, process.argv[1], process.env._]
  for (const directory of String(process.env.PATH || '').split(':')) {
    if (directory) candidates.push(join(directory, 'dsh'))
  }
  for (const candidate of candidates) {
    const root = findPackageRoot(candidate)
    if (root) return root
  }
  throw new Error('factory-orchestrator: no se pudo resolver el runtime activo de @deepseek-ai/dsh; define DSH_RUNTIME_ROOT')
}

const require=createRequire(join(findDshRuntimeRoot(), 'package.json'))
const {defineTool}=await import(require.resolve('@deepseek-ai/dsh-tools'))
const {parentAgentOptionsForDelegation}=await import(require.resolve('@deepseek-ai/dsh-subagent'))
const backend=fileURLToPath(new URL('./factory_team.py',import.meta.url))
export const name='software-factory-orchestrator'
export const inject=['tools','subagents','agents']
export function bridge(request){
 let output
 try{output=execFileSync('python3',['-B',backend],{input:JSON.stringify(request),encoding:'utf8',stdio:['pipe','pipe','pipe'],timeout:60000})}
 catch(error){
  try{const failure=JSON.parse(String(error.stdout));throw Error(failure.error||'Falló el coordinador')}catch(parsed){if(parsed instanceof SyntaxError)throw Error(String(error.stderr||error.message));throw parsed}
 }
 const result=JSON.parse(output)
 if(!result.ok)throw Error(result.error)
 return result.result
}
const textOutput={schema:{type:'string'},render:(_args,result)=>[{type:'text',text:result}]}
const json=value=>JSON.stringify(value,null,2)
const shellQuote=value=>"'"+String(value).replaceAll("'","'\"'\"'")+"'"
export function workerPrompt(t){
 return `Implementa únicamente el pendiente asignado, bajo el preset Software Factory v29.
Primera acción obligatoria: factory_progress con action bind, task ${t.id}, token ${t.token}.
Orquestador padre: ${t.parent_id}. Checkout propio: ${t.repo}. Work-id exacto: ${t.work_id}.
El cwd heredado de DSH puede ser el principal: usa rutas ABSOLUTAS para read/write/edit y workdir literal ${t.repo} en CADA bash.
Contrato ya preparado en ${t.repo}/.software-factory/work/${t.work_id}/contract.json.
Documentos del padre solo durante integración: ${json(t.integration_paths||[])}. Escribe tus notas en el archivo propio indicado en write_paths.
Reserva de escritura: ${json(t.write_paths)}. Dependencias de lectura: ${json(t.read_paths)}. Recursos: ${json(t.resources)}.
Pedido y análisis: ${t.title}\n${t.analysis}
Sigue prepare/init-scope, baseline si required, implementación, commit, preflight, evaluate --global y verify-goal.
Las órdenes shell permitidas son factory.py con --repo/--work-id propios, Git local add/commit/diff/status/log/show/rev-parse, rm de UN archivo relativo no rastreado de tu checkout y dev_commands exactos: ${json(t.dev_commands||[])}.
Comando base exacto (las comillas protegen los espacios): python3 ${shellQuote(fileURLToPath(new URL('./factory.py',import.meta.url)))} status --repo ${shellQuote(t.repo)} --work-id ${shellQuote(t.work_id)}. Sustituye solo status por prepare/init-scope/baseline/test/preflight/estimate/evaluate/verify-goal; evaluate lleva --global. Usa read/glob/grep para inspección, sin ls/cat por shell ni cadenas con ; o &&.
Para ejecutar suites usa factory.py test/baseline/preflight; el coordinador comparte un turno de verificación. Si está ocupado, informa blocked y espera reanudación, sin sondeo.
Usa factory_progress para etapas preparing/implementation/tests, bloqueos y ready. Ready exige commit y aprobación global vigente; la integración/publicación corresponde al padre.
Si necesitas ampliar archivos, recursos o comandos, informa blocked con el motivo y espera revisión de la reserva. Conserva los cambios ajenos y las pruebas antes/después. Una orden de pausa conserva el trabajo.
Al terminar comunica resultados, pruebas, commit, tiempo y pendientes al padre y concluye la activación; el runtime entrega el aviso. El padre mantiene el seguimiento en una sola conversación.`
}
export function apply(ctx){
 const installed=new WeakSet(),owners=new Map(),watchers=new Map(),waking=new Set()
 const activeJobs=agent=>agent?(ctx.get?.('jobs')?.list(agent)||[]).filter(j=>j.ownerSession===agent.session.header.id&&['running','stopping'].includes(j.status)):[]
 const registerOwner=(repo,actor)=>owners.set(repo+'\0'+actor,{repo,actor})
 const api=(agent,request)=>{
  const repo=teamMain(agent)
  if(!repo)throw Error('La sesión necesita un repositorio Git.')
  registerOwner(repo,agent.session.header.id)
  const result=bridge({repo,actor:agent.session.header.id,...request})
  installWatcher(repo,agent.session.header.id)
  return result
 }
 function installWatcher(repo,actor){
  const key=repo+'\0'+actor
  if(watchers.has(key))return
  try{watchers.set(key,watch(join(repo,'.software-factory/orchestration'),{persistent:false},(_event,file)=>{
   if(String(file)==='verification.json')void wakeVerification(repo,actor)
  }))}catch{/* Before plan the directory may not exist. A later API call retries. */}
 }
 async function wakeVerification(repo,actor){
  const key=repo+'\0'+actor
  if(waking.has(key))return
  waking.add(key)
  try{
   const state=bridge({repo,actor,action:'status'}),parent=ctx.agents.get(state.owner)
   if(!parent||state.paused||state.closed||['stop','limited'].includes(modeOf(parent))||state.verification?.active)return
   const first=state.verification?.waiting?.[0],task=state.tasks?.find(t=>t.work_id===first?.work_id)
   if(first?.dispatched||!task||!(['blocked','interrupted'].includes(task.status)||(task.status==='integrating'&&['blocked','interrupted'].includes(task.stage)))||!task.activation_settled)return
   const child=ctx.agents.get(task.child_id)
   if(child&&(child.status==='running'||activeJobs(child).length))return
   if(!child){
    const children=await ctx.subagents.listChildren(state.owner,new AbortController().signal)
    if(!children.some(c=>c.id===task.child_id&&c.kind==='child'&&c.activity==='inactive'))return
   }
   bridge({repo,actor:state.owner,action:'resume-task',task:task.id})
   try{await ctx.subagents.sendMessage(parent,task.child_id,[{type:'text',text:`Se liberó tu turno FIFO de verificación. Continúa ${task.id} desde la operación que esperaba, conservando commit, contrato y evidencia. No repitas pruebas/preflight vigentes sin cambios.`}],{signal:new AbortController().signal})}
   catch(error){bridge({repo,actor:state.owner,action:'progress',task:task.id,stage:'interrupted',note:'Reanudación FIFO no confirmada: '+error.message})}
  }catch{/* Durable queue remains visible in status; never infer approval. */}
  finally{waking.delete(key)}
 }
 const staleNotified=new Map()
 async function checkStale(repo,actor){
  // Ejecutor colgado en silencio (lección de la v29: 28 min en preparing sin jobs,
  // con el usuario preguntando dos veces 'qué estamos esperando'). El aviso despierta
  // al padre con un diagnóstico y una salida concreta; no interrumpe ni decide.
  try{
   const state=bridge({repo,actor,action:'status'})
   if(!state||state.paused||state.closed)return
   const parent=ctx.agents.get(state.owner)
   if(!parent)return
   for(const t of state.tasks||[]){
    const interesting=t.status==='starting'||(t.status==='working'&&t.stage==='preparing')
    if(!interesting)continue
    const updated=Date.parse(t.updated_at)
    if(!Number.isFinite(updated))continue
    const minutes=(Date.now()-updated)/60000
    const key=repo+'\0'+t.id
    if(minutes<30){staleNotified.delete(key);continue}
    const child=ctx.agents.get(t.child_id)
    if(child&&activeJobs(child).length)continue
    if(staleNotified.has(key))continue
    staleNotified.set(key,Date.now())
    try{await ctx.subagents.sendMessage(parent,state.owner,[{type:'text',text:`Factory ${t.id}: lleva ${Math.round(minutes)} minutos sin progreso en una etapa de preparación (sin jobs propios). Revisa factory_team status y listChildren; considera stop-task/interrupt y resume-task con una instrucción acotada, por ejemplo 'entorno ya instalado, corre directo test/preflight/estimate/evaluate y reporta'. No repitas sondeos.`}],{signal:new AbortController().signal})}
    catch{/* El aviso es informativo; el estado queda visible en status. */}
   }
  }catch{/* Nunca interrumpe el ciclo del plugin. */}
 }
 ctx.effect?.(()=>{
  const id=setInterval(()=>{for(const {repo,actor} of [...owners.values()])void checkStale(repo,actor)},5*60*1000)
  return ()=>clearInterval(id)
 })
 function parentOnly(agent){
  if(!agent||agent.session.header.parentSession)throw Error('factory_team pertenece al orquestador raíz.')
 }
 async function interruptAll(agent,state){
  const ids=state.tasks.filter(t=>t.child_id&&['starting','working','blocked','interrupted','integrating'].includes(t.status)).map(t=>t.child_id)
  const failures=[]
  for(const id of ids){
   const child=ctx.agents.get(id)
   for(const job of activeJobs(child)){
    try{ctx.get('jobs').kill(job.id,child,'Software Factory pausa el trabajo propio')}catch(error){failures.push({id,job:job.id,error:error.message})}
   }
   try{ctx.subagents.interrupt(id,{kind:'ancestor',agent})}catch(error){failures.push({id,error:error.message})}
  }
  return failures
 }
 ctx.tools.register(defineTool({
  name:'factory_team',
  description:'Coordina pendientes completos dentro de esta misma sesión. Cada ID de sesión conserva su propio equipo. recover-reservations puede tomar una reserva de otra sesión cargada pero inactiva cuando el runtime confirma que dueño e hijos no tienen jobs; respalda WIP/evidencia y deja pausado el equipo anterior. Conserva locks de sesiones activas, evaluaciones y procesos. record-idea registra una propuesta durable sin ejecutarla; list-ideas la consulta; sync-ideas la incorpora al backlog durante integración y exige commit/reevaluación. plan crea el equipo desde el primer pendiente; add incorpora otros pendientes autorizados sin reiniciar el equipo; start lanza un hijo continuable; status muestra pendientes y runtime sin consumir jueces; pause interrumpe turnos conservando reservas; resume habilita el equipo y resume-task reactiva un hijo. begin/finish-integration integran localmente por turno con aprobación vigente; amend acepta authorize_reevaluate: marca de un solo uso que reemplaza FACTORY_ALLOW_RETRY en dev_commands. abort-integration conserva el trabajo; abandon-unit es la válvula de escape con autorización del dueño cuando una evaluación resulta imposible por invariante (p. ej. base divergente): conserva rama y evidencia, libera la reserva y cierra el equipo si nada queda vivo. merge-integration-base incorpora solo la base registrada en el checkout con turno; después resume-task reevalúa con el mismo hijo. sync-target hace fetch y avance fast-forward, conservando divergencias. La cola FIFO reanuda verificadores asentados al liberarse. No publica ni despliega.',
  parameters:{
   action:{type:'string',required:true,enum:['plan','add','status','start','pause','resume','resume-task','amend','begin-integration','finish-integration','abort-integration','close','reconcile','retry-start','resume-integration','stop-task','inspect-reservations','close-reservation','record-idea','list-ideas','sync-ideas','recover-reservations','merge-integration-base','sync-target','abandon-unit']},
   task:{type:'string',description:'ID del pendiente.'},
   plan:{type:'string',description:'JSON: max_workers 1/2 y tasks con id,title,analysis,write_paths,read_paths,resources [{name,mode:read/write}],depends_on,contract v20 y dev_commands opcionales; integration_paths o nota .md propia, o documentation_omission_reason autorizado. Directorios terminan en /; rutas sin globs.'},
   manifest:{type:'string',description:'Con amend: JSON de rutas/recursos/comandos/análisis/contrato corregidos; integration_base reubicable solo en unidad bloqueada (SHA contenido en HEAD, o null). Conserva identidad.'},
   title:{type:'string',description:'Título de una idea propuesta, sin iniciar ejecución.'},
   description:{type:'string',description:'Pedido literal y detalles de la idea.'},
   priority:{type:'string',enum:['baja','media','alta']},
   backlog_path:{type:'string',description:'Documento canónico relativo de backlog; se sincroniza durante integración.'},
   target_repo:{type:'string',description:'Checkout exacto registrado para close-reservation.'},
   work_id:{type:'string',description:'Dueño exacto de la reserva que se cierra.'},
   reason:{type:'string',description:'Motivo y autorización de recuperación, pausa, reanudación o ajuste.'},
   authorize_reevaluate:{type:'boolean',description:'Con amend: autoriza UNA reevaluación del pendiente (consumida al usarla); sustituye el prefijo FACTORY_ALLOW_RETRY en dev_commands.'}
  },output:textOutput,
  async execute(args,exec){
   const agent=exec.agent;parentOnly(agent)
   if(['stop','limited'].includes(modeOf(agent))&&!['status','inspect-reservations','list-ideas','pause','stop-task','abort-integration',...(modeOf(agent)==='limited'?['record-idea']:[])].includes(args.action))throw Error('El pedido actual limita o detiene el trabajo; conserva el equipo y responde.')
   if(args.action==='sync-ideas'&&activeJobs(agent).length)throw Error('Espera o termina tus jobs antes de modificar el backlog del candidato; después commit y reevaluación.')
   if(['record-idea','list-ideas','sync-ideas'].includes(args.action))return json(api(agent,{action:args.action,title:args.title,description:args.description,priority:args.priority,backlog_path:args.backlog_path,task:args.task}))
   if(args.action==='recover-reservations'){
    if(activeJobs(agent).length)throw Error('Espera o termina tus jobs antes de recuperar reservas antiguas.')
    const repo=teamMain(agent),inspection=api(agent,{action:'inspect-reservations'}),runtime=ctx.agents.list(),verified_idle_sessions=[]
    for(const row of inspection.reservations){
     const owner=runtime.find(candidate=>row.work_id.startsWith('s-'+createHash('sha256').update(candidate.session.header.id).digest('hex').slice(0,16)+'-'))
     if(!owner||owner.status!=='idle'||activeJobs(owner).length)continue
     const children=await ctx.subagents.listChildren(owner.session.header.id,exec.signal)
     let safe=true;const descendants=[]
     for(const child of children.filter(candidate=>candidate.kind==='child')){
      const live=ctx.agents.get(child.id)
      if(child.activity==='running'||(live&&(live.status!=='idle'||activeJobs(live).length))){safe=false;break}
      if(!live&&child.activity!=='inactive'){safe=false;break}
      descendants.push(child.id)
     }
     if(safe)verified_idle_sessions.push(owner.session.header.id,...descendants)
    }
    return json(bridge({repo,actor:agent.session.header.id,action:args.action,reason:args.reason,verified_idle_sessions:[...new Set(verified_idle_sessions)]}))
   }
   if(args.action==='sync-target'){
    if(activeJobs(agent).length)throw Error('Espera o termina tus jobs antes de recuperar reservas antiguas.')
    return json(api(agent,{action:args.action,reason:args.reason}))
   }
   if(args.action==='inspect-reservations')return json(api(agent,{action:args.action}))
   if(args.action==='close-reservation'){
    if(!args.work_id||!args.target_repo||!args.reason)throw Error('Indica reserva, checkout y motivo autorizado; no se cierran por edad.')
    const state=teamState(agent)
    if(state?.tasks.some(t=>t.work_id===args.work_id))throw Error('La reserva pertenece al equipo: usa sus operaciones de pausa/cierre, no mantenimiento externo.')
    const live=ctx.agents.list().filter(a=>args.work_id.startsWith('s-'+createHash('sha256').update(a.session.header.id).digest('hex').slice(0,16)+'-'))
    if(!live.length)throw Error('Propietario no verificable en este runtime; conserva la reserva y retoma su sesión para cerrar su trabajo. No reduzcas umbrales de edad.')
    if(live.some(a=>a.status==='running'||activeJobs(a).length))throw Error('El propietario o sus jobs siguen activos; conserva la reserva.')
    for(const owner of live){
     const children=await ctx.subagents.listChildren(owner.session.header.id,exec.signal)
     if(children.some(c=>c.kind==='child'&&((ctx.agents.get(c.id)?.status==='running')||activeJobs(ctx.agents.get(c.id)).length||(!ctx.agents.get(c.id)&&c.activity==='running'))))throw Error('Un descendiente del propietario está activo o no se pudo confirmar su estado.')
    }
    return json(api(agent,{action:args.action,target_repo:args.target_repo,work_id:args.work_id,reason:args.reason}))
   }
   if(['plan','add'].includes(args.action)){
    const plan=JSON.parse(args.plan)
    for(const task of plan.tasks||[]){
     const documents=[...(task.integration_paths||[]),...(task.write_paths||[])].filter(p=>/\.md$/i.test(p)&&!/(?:^|\/)(?:AGENTS|CLAUDE|SKILL)\.md$/i.test(p))
     if(!documents.length&&!task.documentation_omission_reason?.trim())throw Error('Pendiente '+task.id+': declara nota propia o integration_paths para la documentación final, o documentation_omission_reason autorizado. No pospongas el cierre documental hasta después de integrar.')
    }
    return json(api(agent,{action:args.action,plan}))
   }
   if(args.action==='status'){
    const state=api(agent,{action:'status'})
    if(state.configured===false)return json(state)
    const children=await ctx.subagents.listChildren(agent.session.header.id,exec.signal)
    return json({...state,native_children:children.map(c=>({...c,driver:ctx.agents.get(c.id)?.status==='running'?'running':ctx.agents.get(c.id)?'idle':'not-resident',jobs:activeJobs(ctx.agents.get(c.id)).map(j=>({id:j.id,status:j.status}))}))})
   }
   if(args.action==='reconcile'){
    const snapshot=api(agent,{action:'status'}),children=await ctx.subagents.listChildren(agent.session.header.id,exec.signal),unconfirmed=[]
    for(const t of snapshot.tasks){
     let id=t.child_id
     if(!id&&t.dispatch_label){
      const matches=children.filter(c=>c.kind==='child'&&c.mode==='continuable'&&c.label===t.dispatch_label)
      if(matches.length===1){
       // Binding token is read only by the trusted backend bridge, never status output.
       const recovered=api(agent,{action:'recover-bind',task:t.id,child:matches[0].id})
       id=recovered.child_id
      }
     }
     const native=children.find(c=>c.id===id),live=id&&ctx.agents.get(id)
     if(!activeJobs(live).length&&id&&((live&&live.status!=='running')||(!live&&native?.kind==='child'&&native.activity==='inactive'))){
      api(agent,{action:'settled',child:id,reason:'reconciled-idle; no implica aprobación'})
     }else if(id&&!live)unconfirmed.push({task:t.id,child:id,note:'Actividad nativa ambigua; conserva reservas y consulta el runtime.'})
    }
    return json({...api(agent,{action:'status'}),unconfirmed})
   }
   if(args.action==='start'||args.action==='retry-start'){
    if(args.action==='retry-start'){
     const snapshot=api(agent,{action:'status'}),t=snapshot.tasks.find(t=>t.id===args.task),children=await ctx.subagents.listChildren(agent.session.header.id,exec.signal)
     if(children.some(c=>c.kind==='child'&&c.label===t?.dispatch_label))throw Error('Existe un hijo nativo: usa reconcile y resume-task; no crees otro ejecutor.')
    }
    const t=api(agent,{action:args.action==='start'?'reserve':'retry-reserve',task:args.task,reason:args.reason})
    try{
     exec.signal.throwIfAborted()
     const result=await ctx.subagents.startActivation({provider:'spawn',label:t.dispatch_label,parent:agent,prompt:[{type:'text',text:workerPrompt(t)}],agentOptions:parentAgentOptionsForDelegation(agent),maxDepth:1,signal:exec.signal,delivery:'parent'})
     // The child's first bind can win this race; exact-id rebinding is idempotent.
     const bound=api(agent,{action:'bind',task:t.id,child:result.childId,token:t.token})
     return json({started:true,task:t.id,child_id:result.childId,repo:bound.repo,work_id:bound.work_id,instruction:'El runtime avisará al concluir. Inicia otro pendiente compatible o termina tu turno con un avance; espera eventos, sin sondeos.'})
    }catch(error){
     try{api(agent,{action:'progress',task:t.id,stage:'interrupted',note:'Inicio no confirmado: '+error.message})}catch{}
     throw error
    }
   }
   if(args.action==='stop-task'){
    const snapshot=api(agent,{action:'status'}),t=snapshot.tasks.find(t=>t.id===args.task)
    if(!t)throw Error('Pendiente desconocido.')
    const failures=await interruptAll(agent,{tasks:[t]})
    api(agent,{action:'progress',task:t.id,stage:'interrupted',note:args.reason||'Interrupción del pendiente solicitada'})
    return json({task:t.id,interrupt_requested:true,failures,note:'Conserva reservas hasta confirmar fin de activación y jobs.'})
   }
   if(args.action==='pause'){
    const state=api(agent,{action:'pause',reason:args.reason})
    return json({...state,interrupt_failures:await interruptAll(agent,state),note:'Interrupción solicitada; la confirmación de fin llega por evento. Las reservas permanecen.'})
   }
   if(args.action==='resume-task'){
    const snapshot=api(agent,{action:'status'}),previous=snapshot.tasks.find(t=>t.id===args.task)
    if(previous?.child_id&&(ctx.agents.get(previous.child_id)?.status==='running'||activeJobs(ctx.agents.get(previous.child_id)).length))throw Error('El agente aún está activo; espera su aviso de fin antes de reanudar.')
    const t=api(agent,{action:'resume-task',task:args.task})
    try{await ctx.subagents.sendMessage(agent,t.child_id,[{type:'text',text:`Continúa el pendiente ${t.id}; vuelve a leer contrato, alcance, baseline, reservas y estado en disco. ${t.status==='integrating'?'Conservas el turno de integración: la base la incorpora el padre con merge-integration-base; reevalúa el resultado, reporta ready y termina la activación.':''} ${args.reason||''}`}],{signal:exec.signal})}
    catch(error){api(agent,{action:'progress',task:t.id,stage:'interrupted',note:'Reanudación no confirmada: '+error.message});throw error}
    return json({resumed:t.id,child_id:t.child_id})
   }
   if(['begin-integration','resume-integration','merge-integration-base','finish-integration'].includes(args.action)){
    const state=api(agent,{action:'status'}),t=state.tasks.find(t=>t.id===args.task)
    if(t?.child_id&&(ctx.agents.get(t.child_id)?.status==='running'||activeJobs(ctx.agents.get(t.child_id)).length))throw Error('El ejecutor sigue activo; espera el aviso de fin antes de integrar.')
   }
   if(args.action==='abandon-unit'){
    const snapshot=api(agent,{action:'status'}),t=snapshot.tasks.find(t=>t.id===args.task)
    if(!t)throw Error('Pendiente desconocido.')
    if(t.child_id&&(ctx.agents.get(t.child_id)?.status==='running'||activeJobs(ctx.agents.get(t.child_id)).length))throw Error('El ejecutor sigue activo; stop-task antes de abandonar.')
   }
   if(args.action==='amend'){
    const snapshot=api(agent,{action:'status'}),t=snapshot.tasks.find(t=>t.id===args.task)
    if(t?.child_id&&(ctx.agents.get(t.child_id)?.status==='running'||activeJobs(ctx.agents.get(t.child_id)).length))throw Error('Espera el fin de activación antes de revisar reservas.')
    return json(api(agent,{action:'amend',task:args.task,manifest:JSON.parse(args.manifest),reason:args.reason,authorize_reevaluate:!!args.authorize_reevaluate}))
   }
   return json(api(agent,{action:args.action,task:args.task,reason:args.reason}))
  }
 }))
 ctx.tools.register(defineTool({
  name:'factory_progress',description:'Ejecutor: bind vincula tu identidad a la reserva inicial. update informa etapa o bloqueo; ready verifica commit, rutas y aprobación. Las reservas permanecen al bloquearse. Los avisos relevantes se envían al padre.',
  parameters:{action:{type:'string',required:true,enum:['bind','update']},task:{type:'string',description:'ID asignado; obligatorio para bind.'},token:{type:'string',description:'Token inicial de asignación para bind.'},stage:{type:'string',enum:['preparing','implementation','tests','blocked','ready','interrupted']},note:{type:'string'}},output:textOutput,
  async execute(args,exec){
   const agent=exec.agent,state=teamState(agent)
   if(!state||!teamChild(agent,state))throw Error('factory_progress solo acepta un hijo del orquestador de este repositorio.')
   registerOwner(state.main_repo,state.owner)
   const request={repo:state.main_repo,actor:state.owner,child:agent.session.header.id}
   if(args.action==='bind')return json(bridge({...request,action:'bind',task:args.task,token:args.token}))
   const t=workerBinding(agent)
   if(!t)throw Error('Vincula primero el ejecutor.')
   if(args.stage==='ready'&&activeJobs(agent).length)throw Error('Detén y confirma tus jobs de servidor/build antes de ready; conserva la reserva.')
   const result=bridge({...request,action:'progress',task:t.id,stage:args.stage,note:args.note||''})
   let notification_error
   if(t.stage!==args.stage){
    try{await ctx.subagents.sendMessage(agent,state.owner,[{type:'text',text:`Factory ${t.id}: ${args.stage}. ${args.note||''}`}],{signal:exec.signal})}
    catch(error){notification_error=error.message}
   }
   return json({saved:true,task:t.id,status:result.tasks.find(x=>x.id===t.id)?.status,...(notification_error?{notification_error}: {})})
  }
 }))
 ctx.on('agent/pre-step',async ({agent,messages},next)=>{
  if(!installed.has(agent)){
   installed.add(agent);agent.ctx.inject(['tools'],scope=>scope.tools.guard(teamGuardReason))
  }
  const state=teamState(agent)
  if(state){
   registerOwner(state.main_repo,state.owner)
   if(agent.session.header.id===state.owner){
    observe(agent,messages||[])
    installWatcher(state.main_repo,state.owner)
    void wakeVerification(state.main_repo,state.owner)
    const explicitLimit=(messages||[]).some(m=>m.source?.kind==='user'&&(m.content||[]).some(b=>b.type==='text'&&/\bno (?:hagas cambios|modifiques|cambies)\b/i.test(b.text)))
    if((modeOf(agent)==='stop'||explicitLimit)&&!state.paused){
     const paused=api(agent,{action:'pause',reason:'Orden directa del usuario de detenerse'})
     await interruptAll(agent,paused)
    }
   }
  }
  return next()
 })
 ctx.on('subagent/end',info=>{
  for(const {repo,actor} of owners.values()){
   let state
   try{state=bridge({repo,actor,action:'status'})}catch{continue}
   const t=state.tasks?.find(t=>t.child_id===info.id)
   if(t){
    try{bridge({repo,actor:state.owner,action:'settled',child:info.id,reason:info.stopReason});void wakeVerification(repo,state.owner)}catch{}
   }
  }
 })
}
