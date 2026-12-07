import {readonlyShell} from './factory-shell-read-v1.js'
// Cooperative tool boundary; shell scripts are additionally audited at factory gates.
import {existsSync,realpathSync} from 'node:fs'
import {dirname,isAbsolute,relative,resolve} from 'node:path'
import {homedir} from 'node:os'
import {fileURLToPath} from 'node:url'
import {teamState,teamChild,workerBinding,inside,covered} from './factory-team-runtime-v1.js'
import {commandWords} from './factory-runtime-v6.js'
const factoryPath=fileURLToPath(new URL('./factory.py',import.meta.url))
const phasePath=fileURLToPath(new URL('./factory-phase.py',import.meta.url))
const reads=new Set(['read','glob','grep','list','ls','web','list_agents','list_subagent_models'])
const lifecycle=new Set(['subagent','subagent_fork','subagent_codex','subagent_claude_code','workflow','ralph'])
const factoryReads=new Set(['status','check','fingerprint','estimate','usage','metrics','watch','verify','verify-goal','prepare','resume-state','next','ci-gates'])
const workerFactory=new Set([...factoryReads,'init-scope','test','baseline','preflight','evaluate','cancel','revise-baseline-tests','annotate'])
function physical(target){
 let parent=target,tail=[]
 while(!existsSync(parent)&&dirname(parent)!==parent){tail.unshift(parent.slice(dirname(parent).length+1));parent=dirname(parent)}
 return resolve(realpathSync(parent),...tail)
}
export function teamGuardReason(e){
 try{return check(e)}catch(error){return 'No se puede comprobar el aislamiento del equipo: '+error.message}
}
function check(e){
 const state=teamState(e.agent)
 if(e.name==='bash'&&!e.agent?.session?.header?.parentSession&&!workerBinding(e.agent)&&readonlyShell(e.arguments?.command||''))return
 if(!state){
  const header=e.agent?.session?.header,args=e.arguments||{}
  if(!header?.cwd||header.parentSession||inside(fileURLToPath(new URL('.',import.meta.url)),header.cwd))return
  if(['write','edit'].includes(e.name)){
   const target=resolve(args.workdir||header.cwd,args.file_path||args.path||'')
   if(inside(header.cwd,target)&&!inside(resolve(header.cwd,'.software-factory'),target))return 'El agente principal coordina: crea el plan con factory_team y delega la implementación con start, incluso para un solo pendiente.'
  }
  if(e.name==='bash'){
   const words=commandWords(args.command||'')
   if(words.includes('--help'))return
   const i=words.findIndex(w=>/(?:^|\/)factory\.py$/.test(w))
   if(i>=0&&['start-work','init-scope','baseline','preflight','evaluate','test'].includes(words[i+1]))return 'Inicia el ejecutor mediante factory_team plan/start; el padre conserva la coordinación.'
   if(words.some(w=>['>','>>','touch','tee','cp','mv','rm','mkdir'].includes(w))&&resolve(args.workdir||header.cwd)===resolve(header.cwd))return 'Para implementar en el proyecto usa el ejecutor reservado por factory_team; prepara el análisis sin modificar el destino.'
  }
  return
 }
 const child=teamChild(e.agent,state),task=workerBinding(e.agent),args=e.arguments||{}
 if(child&&!task){
  if(e.name==='factory_progress'&&args.action==='bind')return
  return 'Ejecutor sin vincular: usa factory_progress bind antes de cualquier otra herramienta.'
 }
 if(!task){
  if(e.agent?.session?.header?.id!==state.owner){
   if(['write','edit','bash',...lifecycle].includes(e.name))return 'Hay un equipo activo de otra sesión. Consulta su estado y usa otro proyecto; conserva las reservas existentes.'
   return
  }
  const target=(args.agent!==void 0?args.agent:args.agent_id)
  if(e.name==='send_message'&&target!==void 0&&state.tasks.some(t=>t.child_id===target))return 'Usa factory_team resume-task para reactivar un ejecutor con reservas y límite vigentes.'
  if(lifecycle.has(e.name))return 'En modo equipo, asigna ejecutores mediante factory_team start; mantiene reservas y límite de concurrencia.'
  if(e.name==='update_goal'&&args.action==='complete'&&state.tasks.some(t=>t.status!=='integrated'))return 'El equipo tiene pendientes sin integrar; informa su estado sin declarar todo completo.'
  if(e.name==='bash'){
   const words=commandWords(args.command||''),dir=resolve(args.workdir||e.agent.session.header.cwd)
   if(words.some(w=>w.includes('.software-factory/orchestration')||/factory_team\.py$/.test(w)))return 'Registro protegido: usa factory_team.'
   const touched=state.tasks.filter(t=>t.repo&&(inside(t.repo,dir)||words.some(w=>isAbsolute(w)&&inside(t.repo,w))))
   const at=words.indexOf(factoryPath),action=at>=0?words[at+1]:undefined
   const diagnostic=factoryReads.has(action)
   const publishIntegrated=['publish','annotate','end-work'].includes(action)&&touched.length===1&&touched[0].status==='integrated'
   if(touched.some(t=>state.integration?.task===t.id&&!t.activation_settled)&&!diagnostic)return 'El ejecutor aún usa el checkout de integración; espera su fin.'
   if(touched.some(t=>state.integration?.task!==t.id)&&!diagnostic&&!publishIntegrated)return 'La carpeta está reservada al ejecutor; espera ready y su turno de integración.'
   if(words.some(w=>['>','>>',';','&&','||','|','&','\n'].includes(w)))return 'El orquestador usa una operación por llamada para conservar el destino y las reservas.'
   const readGit=words[0]==='git'&&['status','diff','show','log','rev-parse','ls-files'].includes(words[1])
   const readShell=['pwd','ls','rg','cat'].includes(words[0])&&!words.some(w=>['>','>>',';','&&','||','|','&','\n'].includes(w))
   if(dir===state.main_repo&&!diagnostic&&!publishIntegrated&&!readGit&&!readShell)return 'El principal es destino de integración; usa factory_team para modificarlo.'
   if(state.paused&&!diagnostic&&!readGit&&!readShell)return 'Equipo pausado; conserva archivos y espera reanudación.'
  }
  if(['write','edit'].includes(e.name)){
   const path=resolve(args.workdir||e.agent.session.header.cwd,args.file_path||args.path||'')
   if(inside(resolve(state.main_repo,'.software-factory/orchestration'),path))return 'Registro protegido: usa factory_team.'
   const owner=state.tasks.find(t=>t.repo&&inside(t.repo,path))
   if(owner&&state.integration?.task===owner.id&&!owner.activation_settled)return 'Espera el fin del ejecutor antes de editar durante integración.'
   if(owner&&state.integration?.task!==owner.id)return 'El ejecutor conserva su carpeta; el orquestador solo la modifica durante su turno de integración.'
   if(state.paused)return 'Equipo pausado; conserva los archivos.'
   if(owner&&!covered(relative(owner.repo,path).replace(/\\/g,'/'),[...owner.write_paths,...(owner.integration_paths||[])]))return 'La corrección de integración queda fuera de la reserva; aborta y revisa el alcance.'
   if(!owner&&inside(state.main_repo,path)&&!inside(resolve(state.main_repo,'.software-factory'),path))return 'El principal es destino de integración; implementa mediante el ejecutor asignado.'
  }
  return
 }
 if(e.name==='factory_progress'||e.name==='job_output'||e.name==='job_kill')return
 if(e.name==='send_message'){const target=(args.agent!==void 0?args.agent:args.agent_id);return (target==='lead'||target===state.owner)?undefined:'El ejecutor solo comunica avances a su orquestador.'}
 if(reads.has(e.name))return
 if(state.paused||!['working','integrating'].includes(task.status)||['blocked','interrupted'].includes(task.stage))return 'Ejecutor pausado/sin permiso activo. Conserva el trabajo y reporta al orquestador.'
 if(lifecycle.has(e.name)||e.name==='factory_team'||e.name==='update_goal'||e.name==='interrupt_agent')return 'El ejecutor resuelve su pendiente; asignación, integración y control pertenecen al orquestador.'
 if(['write','edit'].includes(e.name)){
  const value=args.file_path||args.path
  if(!value||!isAbsolute(value))return 'En modo equipo usa rutas absolutas dentro de tu checkout.'
  const target=resolve(value),rel=relative(task.repo,target).replace(/\\/g,'/')
  if(!inside(task.repo,target)||!inside(task.repo,physical(target)))return 'No escribas fuera del checkout propio ni mediante enlaces a otra carpeta.'
  if(rel.startsWith('.software-factory/work/'+task.work_id+'/')&&rel.endsWith('/contract.json'))return
  if(!covered(rel,task.write_paths))return 'Archivo fuera de write_paths: bloquea el pendiente y solicita revisión de alcance con factory_progress.'
  return
 }
 if(e.name==='bash'){
  if(!args.workdir||resolve(args.workdir)!==task.repo)return 'Bash del ejecutor requiere workdir literal de su checkout: '+task.repo
  const words=commandWords(args.command||'')
  const comillas=' Los dev_commands declarados se invocan con la orden completa entre comillas: bash -c "<orden>".'
  if(words.some(w=>w==='..'||w.startsWith('../')))return 'Conserva las rutas shell dentro del checkout propio.'+comillas
  if(words.some(w=>w==='cd'||w==='-C'||w==='--git-dir'||w.startsWith('--git-dir=')||w==='--work-tree'||w.startsWith('--work-tree=')))return 'No redirijas el entorno de trabajo del ejecutor; conserva workdir y usa rutas propias.'+comillas
  const phaseCall=words[0]==='python3'&&words[1]===phasePath&&['mark','report'].includes(words[2])
  if(words.some(w=>w.startsWith('/')&&!inside(task.repo,w)&&!['/dev/null'].includes(w)&&w!==factoryPath&&w!==phasePath&&!(phaseCall&&inside(join(homedir(),'.dsh','sessions'),w))))return 'Ruta externa en shell: usa herramientas de lectura para inspeccionar y conserva las escrituras en tu checkout.'
  if(words.includes('git')&&words.some(w=>['push','merge','rebase','reset','clean','worktree','config'].includes(w)))return 'Integración, publicación y mantenimiento Git corresponden al orquestador.'
  if(words.some(w=>/factory_team\.py$/.test(w)))return 'Usa factory_progress; el ejecutor no edita el registro del equipo.'
  for(let i=0;i<words.length;i++)if(/(?:^|\/)factory\.py$/.test(words[i])){
   const action=words[i+1]
   if(!workerFactory.has(action))return 'Operación de fábrica reservada al orquestador: '+action
   const get=key=>{const at=words.indexOf(key);return at>=0?words[at+1]:words.find(w=>w.startsWith(key+'='))?.slice(key.length+1)}
   if(!factoryReads.has(action)&&(get('--work-id')!==task.work_id||get('--repo')!==task.repo))return 'Usa --repo y --work-id exactos del pendiente asignado.'
  }
  if(words.some(w=>(w.includes('.software-factory/orchestration')||w.includes('/checkouts/'))&&!w.includes(task.repo)))return 'No modifiques registros ni carpetas de otros ejecutores.'
  if(words.some(w=>[';','&&','||','|','\n','&','>','>>','<'].includes(w)))return 'Usa una invocación argv por llamada, sin composición de shell.'+comillas
  const factoryCall=words[0]==='python3'&&words[1]===factoryPath&&workerFactory.has(words[2])
  if(phaseCall){const i=words.indexOf('--marks');if(i<0||!inside(resolve(task.repo,'.software-factory/work',task.work_id),resolve(words[i+1]||'')))return 'Las marcas del ejecutor deben estar en su carpeta de control.'}
  const gitCall=words[0]==='git'&&['add','commit','diff','status','log','show','rev-parse'].includes(words[1])
  const rmScratch=words[0]==='rm'&&words.length===2&&!words[1].startsWith('-')&&!isAbsolute(words[1])&&!words[1].includes('..')
  const declared=(task.dev_commands||[]).some(argv=>JSON.stringify(argv)===JSON.stringify(words))
  const desalineado=(task.dev_commands||[]).find(argv=>argv.length===3&&argv[0]==='bash'&&argv[1]==='-c'&&words.slice(2).join(' ')===argv[2])
  if(!declared&&desalineado)return 'Ese dev_command está declarado pero llegó sin comillas: escríbelo como bash -c "'+desalineado[2]+'" para que el shell lo reciba como una sola orden.'
  if(!factoryCall&&!phaseCall&&!gitCall&&!rmScratch&&!declared)return 'Comando no declarado: usa factory.py para pruebas o solicita dev_commands al orquestador; los dev_commands con bash -c se invocan con la orden completa entre comillas.'
  return
 }
 return 'Herramienta sin aislamiento declarado para el ejecutor: '+e.name+'. Consulta al orquestador.'
}
