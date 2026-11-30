import {execFileSync} from 'node:child_process'
import {existsSync} from 'node:fs'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {root,cwdOf,activeWork,modeOf,workRepoOf,workPrefix,ownerWork} from './factory-runtime-v6.js'
export const name='software-factory-goal-guard'
const installed=new WeakSet()
export function goalGuardReason(execution) {
 if(execution?.name!=='update_goal' || execution.arguments?.action!=='complete' || !root(execution.agent))return undefined
 const agent=execution.agent
 let id
 try{const owner=ownerWork(workRepoOf(agent));id=owner?.startsWith(workPrefix(agent))?owner:undefined}catch{return 'No se pudo leer la reserva de fábrica; informa el problema sin reparar archivos ajenos.'}
 if(!id)return undefined
 if(['stop','limited'].includes(modeOf(agent)))return 'El usuario limitó o detuvo el trabajo. No marques este objetivo completo ni repares el gate; responde al pedido actual y termina.'
 const cwd=workRepoOf(agent)
 if(!existsSync(join(cwd,'.software-factory','work',id,'scope.json')))return 'Falta el alcance del trabajo reservado; informa el bloqueo, sin modificar contratos de otras sesiones.'
 try {
  execFileSync('python3',[fileURLToPath(new URL('./factory.py',import.meta.url)),'verify-goal','--repo',cwd,'--work-id',id],{encoding:'utf8',timeout:45000,stdio:'pipe'})
 } catch(error) {
  return 'El objetivo inscrito no tiene aprobación global vigente: '+String(error.stdout || error.stderr || error.message).trim().slice(0,1200)+'. No declares completo. Si el usuario pidió continuar la implementación, evalúa este trabajo; una orden de parar prevalece.'
 }
}
export function apply(ctx) {
 ctx.on('agent/pre-step',({agent},next)=>{
  if(root(agent) && !installed.has(agent)) {
   installed.add(agent)
   agent.ctx.inject(['tools'],scope=>scope.tools.guard(goalGuardReason))
  }
  return next()
 })
}
