import {apply as previous,writeReason as legacyWrite,bashReason as legacyBash} from './factory-stop-guard-v11.js'
import {commandWords,executionContext,root} from './factory-runtime-v6.js'
import {readFileSync} from 'node:fs'
import {relative,resolve} from 'node:path'
export const name='software-factory-stop-guard'
const installed=new WeakSet()
function preservationReason(execution){
 if(!root(execution.agent)||!['write','edit'].includes(execution.name))return
 const target=execution.arguments?.file_path||execution.arguments?.path
 if(!target)return
 const {cwd,mine}=executionContext(execution)
 if(!mine)return
 const path=resolve(execution.arguments?.workdir||cwd,target),rel=relative(cwd,path).replace(/\\/g,'/')
 if(rel.startsWith('.software-factory/'))return
 let scope
 try{scope=JSON.parse(readFileSync(resolve(cwd,'.software-factory/work',mine,'scope.json'),'utf8'))}catch{return}
 if(![19,20].includes(scope.planning_version))return
 if(scope.planning_version===20&&scope.preservation_mode==='light'){
  if((scope.light_paths||[]).includes(rel))return
  return 'El modo light solo permite los documentos exactos de light_paths. Un cambio funcional requiere plan required y línea base anterior.'
 }
 if((scope.baseline_setup_paths||[]).includes(rel))return
 try{
  const baseline=JSON.parse(readFileSync(resolve(cwd,'.software-factory/work',mine,'baseline.json'),'utf8'))
  if(baseline.status==='passed')return
 }catch{}
 return 'Antes de modificar implementación o documentación, ejecuta baseline con --repo y --work-id propios. Solo las pruebas/fixtures declaradas en baseline_setup_paths pueden escribirse antes. Una línea base roja requiere diagnóstico; no se convierte en aprobación.'
}
export const writeReason=e=>legacyWrite(e)||preservationReason(e)
// v30: el orquestador o un ejecutor no duerme para esperar hijos/jobs; el aviso
// de fin despierta. Un `sleep` al frente del comando es sondeo con el turno
// abierto (lección del 2026-12-04: `sleep 300` en cadena mantuvo al padre
// residente toda la noche). Solo el sleep a caballo del comando; los sleeps
// dentro de un script (`bash -c "… sleep 2 …"`) no pasan por aquí.
function sleepPollReason(e){
 if(e.name!=='bash')return
 const words=commandWords(e.arguments?.command||'')
 if(words[0]!=='sleep')return
 const match=/^(\d+)(s|m|h)?$/.exec(words[1]||'')
 if(!match)return
 const seconds=Number(match[1])*({s:1,m:60,h:3600}[match[2]||'s']||1)
 if(seconds<=60)return
 return `No esperes durmiendo (${seconds} s): termina tu turno y el aviso de fin te despierta, o espera con watch en segundo plano. Un sondeo con sueño solo mantiene la sesión residente sin producir nada.`
}
export const bashReason=e=>sleepPollReason(e)||legacyBash(e)
export function apply(ctx){
 previous(ctx)
 ctx.on('agent/pre-step',({agent},next)=>{
  if(!installed.has(agent)){
   installed.add(agent);agent.ctx.inject(['tools'],scope=>scope.tools.guard(preservationReason))
  }
  return next()
 })
}
