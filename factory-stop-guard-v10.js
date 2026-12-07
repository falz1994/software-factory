// v10: controles adicionales sobre v9; conserva las políticas históricas.
import {apply as legacyApply,writeReason as legacyWrite,bashReason as legacyBash} from './factory-stop-guard-v9.js'
import {rolloutGateBlocked} from './factory-stop-guard-v9.js'
export {rolloutGateBlocked} from './factory-stop-guard-v9.js'
import {cwdOf,modeOf,executionContext,approvedReport} from './factory-runtime-v6.js'
import {dirname,isAbsolute,relative,resolve} from 'node:path'
import {realpathSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
export const name='software-factory-stop-guard'
const WRITE_MARK_RE=/(sed\s+(?:-i|--in-place)|\b(?:tee|touch|install|cp|mv|rm)\s+|>{1,2}\s*[^&]|python3?\s+(?:-c|-|<<)|write_text\(|open\([^)]*['"]w['"])/
const installed=new WeakSet()
// Controles cooperativos: no sustituyen permisos del sistema ni analizan todo shell.
const PRESET_DIR=dirname(fileURLToPath(import.meta.url))
const inside=(base,path)=>{const r=relative(base,path);return !r||(!r.startsWith('..')&&!isAbsolute(r))}
function presetMaintenance(agent){return inside(PRESET_DIR,resolve(cwdOf(agent)))}
const PRESET_MSG='La sesión de producto no puede modificar Software Factory ni la configuración de sus jueces. Conserva la evidencia del fallo y reporta el bloqueo; el mantenimiento del preset se hace en una sesión dedicada abierta en '+PRESET_DIR+'.'
function sharedPresetWrite(agent,target,workdir){
 if(presetMaintenance(agent))return false
 let path=resolve(workdir||cwdOf(agent),target)
 try{path=realpathSync(path)}catch{}
 return inside(PRESET_DIR,path)
}
function sharedPresetBash(agent,command){
 if(presetMaintenance(agent))return false
 const references=command.includes(PRESET_DIR)||/\.dsh\/\.agent-presets\/software-factory/.test(command)
 if(!references)return false
 // Diagnósticos Python y redirecciones a logs externos no escriben el preset.
 const mutation=/\b(?:sed\s+(?:-i|--in-place)|cp|mv|rm|tee|install|chmod|chown|truncate)\s|\.(?:write_text|write_bytes|unlink)\(|open\([^)]*['"][wax]['"]|os\.(?:remove|unlink|rename|replace)\(|shutil\.(?:copy|move|rmtree)/
 if(mutation.test(command))return true
 for(const m of command.matchAll(/>{1,2}\s*["']?([^\s"';&|]+)/g)){
  const target=m[1].replace(/^~(?=\/)/,process.env.HOME||'~')
  if(sharedPresetWrite(agent,target))return true
 }
 return false
}
export function infrastructureMutation(command){
 if(/\b(?:scp|rsync)\b/.test(command)&&/:/.test(command))return true
 const remote=/\bssh\b/.test(command)
 const hostConfig=/\/etc\/(?:nginx|systemd)\//.test(command)
 if(!remote&&!hostConfig)return false
 return /\b(?:systemctl|service)\s+(?:--[\w-]+\s+)*(?:reload|restart|start|stop|enable|disable)\b|service\s+[\w@.-]+\s+(?:reload|restart|start|stop)\b|nginx\s+-s\s+(?:reload|stop)|docker(?:-compose|\s+compose)\s+(?:[^;&|]*?\s)?(?:up|down|restart|pull)\b|apply[-_]nginx|\b(?:sed\s+-i|tee|install|cp|mv|rm|touch|chmod|chown)\b|write_text\(|write_bytes\(/.test(command)||(/\/etc\//.test(command)&&/>>?/.test(command))
}
function additionalWrite(execution){
 if(!['write','edit'].includes(execution.name))return undefined
 const target=execution.arguments?.file_path||execution.arguments?.path
 if(target&&sharedPresetWrite(execution.agent,target,execution.arguments?.workdir))return PRESET_MSG
}
function additionalBash(execution){
 if(execution.name!=='bash')return undefined
 const agent=execution.agent,command=execution.arguments?.command||''
 if(sharedPresetBash(agent,command))return PRESET_MSG
 if(!infrastructureMutation(command)&&!/factory\.py["']?\s+publish\b/.test(command))return undefined
 if(['stop','limited'].includes(modeOf(agent)))return 'El pedido actual no autoriza desplegar: no cambies servicios ni configuración remota.'
 const {cwd,mine}=executionContext(execution)
 if(!mine||!approvedReport(cwd,mine))return 'El despliegue por SSH, transferencia o publish requiere reserva propia y evaluación global vigente en esta copia. Ejecuta status y verify-goal con --repo y --work-id antes de mutar producción.'
 return rolloutGateBlocked(cwd,mine)
}
export const writeReason=execution=>additionalWrite(execution)||legacyWrite(execution)
export const bashReason=execution=>additionalBash(execution)||legacyBash(execution)
export function apply(ctx){
 legacyApply(ctx)
 ctx.on('agent/pre-step',({agent},next)=>{
  if(!installed.has(agent)){
   installed.add(agent)
   agent.ctx.inject(['tools'],scope=>scope.tools.guard(execution=>additionalWrite(execution)||additionalBash(execution)))
  }
  return next()
 })
}
