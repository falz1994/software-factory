import {readonlyShell} from './factory-shell-read-v1.js'
// v14: intención antes de ruta; comandos mutantes con identificación explícita.
import {apply as previous,writeReason as legacyWrite,bashReason as legacyBash} from './factory-stop-guard-v10.js'
import {modeOf,root,workPrefix,executionContext,commandWords,cwdOf} from './factory-runtime-v6.js'
import {dirname,relative,resolve,isAbsolute} from 'node:path'
import {fileURLToPath} from 'node:url'
import {existsSync} from 'node:fs'
export const name='software-factory-stop-guard'
const preset=dirname(fileURLToPath(import.meta.url)),installed=new WeakSet()
const inside=(base,path)=>{const rel=relative(base,path);return !rel||(!rel.startsWith('..')&&!isAbsolute(rel))}
const scratch=/^(?:\.software-factory|\.run|\.audit|shots|\.cache)(?:\/|$)/
const document=/^(?:(?:specs|docs|Documentacion)\/.*|[^/]+)\.md$/

function writeCheck(execution){
 if(!['write','edit'].includes(execution.name))return
 const mode=modeOf(execution.agent),target=execution.arguments?.file_path||execution.arguments?.path
 if(mode==='stop')return 'El usuario pidió parar: no escribas archivos; cancela y reporta el estado.'
 if(!target)return
 const {cwd,mine}=executionContext(execution),path=resolve(execution.arguments?.workdir||cwd,target),rel=relative(cwd,path).replace(/\\/g,'/')
 if(mode==='limited'&&!document.test(rel)&&!scratch.test(rel))return 'El pedido solo autoriza revisión o documentación; no escribas implementación.'
 if(!root(execution.agent)||inside(preset,resolve(cwdOf(execution.agent))))return
 if(!scratch.test(rel)&&!document.test(rel)&&(!mine||!existsSync(resolve(cwd,'.software-factory/work',mine,'scope.json'))))
  return 'Implementación sin alcance inscrito: usa contrato, init-scope y --work-id propio antes de escribir en '+rel+'.'
}

function bashCheck(execution){
 if(execution.name!=='bash')return
 if(!execution.agent?.session?.header?.parentSession&&readonlyShell(execution.arguments?.command||''))return
 const all=commandWords(execution.arguments?.command||''),mode=modeOf(execution.agent)
 const commandAt=i=>i===0||[';','&&','||','|','\n','&','sudo','time','command','exec'].includes(all[i-1])
 const mutating=all.some((w,i)=>commandAt(i)&&(['tee','touch','cp','mv','rm','install'].includes(w)||(w==='sed'&&all.slice(i+1).some(x=>x==='-i'||x==='--in-place'))))
 const redirects=all.flatMap((w,i)=>['>','>>'].includes(w)&&all[i+1]&&all[i+1]!=='&'&&all[i+1]!=='/dev/null'?[all[i+1]]:[])
 const context=executionContext(execution)
 const writesCode=redirects.some(t=>inside(context.cwd,resolve(context.cwd,t))&&!scratch.test(relative(context.cwd,resolve(context.cwd,t)).replace(/\\/g,'/')))
 const gitMutation=all.some((w,i)=>commandAt(i)&&w==='git'&&['commit','push','reset','checkout','switch'].includes(all[i+1]))
 if(mode==='stop'&&(mutating||gitMutation||redirects.length||/\.(?:write_text|write_bytes)\(|open\([^)]*["'][wax]["']/.test(execution.arguments?.command||'')))
  return 'El usuario pidió parar: no ejecutes escrituras ni operaciones Git mutantes.'
 if((mutating||writesCode)&&root(execution.agent)&&!inside(preset,resolve(cwdOf(execution.agent)))){
  const {cwd,mine}=executionContext(execution)
  if(['stop','limited'].includes(mode))return 'El pedido actual no autoriza escrituras por shell; usa la herramienta de documentación solo para lo pedido.'
  if(!mine||!existsSync(resolve(cwd,'.software-factory/work',mine,'scope.json')))
   return 'Escritura por shell sin alcance inscrito: registra el trabajo antes de modificar archivos.'
 }
 for(let at=0;at<all.length;at++){
  if(!/(?:^|\/)factory\.py$/.test(all[at]))continue
  let end=at+1;while(end<all.length&&![';','&&','||','|','\n','&'].includes(all[end]))end++
  const words=all.slice(at,end),action=words[1]
  if(words.includes('--help'))continue
  if(action===undefined)continue
  const readonly=['status','check','fingerprint','estimate','usage','metrics','watch','verify','verify-goal','prepare','resume-state','next','judge'].includes(action)||(action==='gc'&&!words.includes('--apply'))
  if(readonly)continue
  if(['stop','limited'].includes(mode)&&!['cancel','end-work','annotate'].includes(action))
   return 'El pedido actual no autoriza operaciones mutantes de fábrica: '+action+'.'
  const key=words.indexOf('--work-id'),id=key>=0?words[key+1]:words.find(w=>w.startsWith('--work-id='))?.slice(10)
  const prefix=workPrefix(execution.agent)
  if(!prefix||!id?.startsWith(prefix))return 'La operación '+action+' requiere --work-id del prefijo de esta sesión: '+(prefix||'no disponible')+'.'
 }
}

export const writeReason=e=>writeCheck(e)||legacyWrite(e)
export const bashReason=e=>bashCheck(e)||legacyBash(e)
export function apply(ctx){
 previous(ctx)
 ctx.on('agent/pre-step',({agent},next)=>{
  if(!installed.has(agent)){
   installed.add(agent)
   agent.ctx.inject(['tools'],scope=>scope.tools.guard(e=>writeCheck(e)||bashCheck(e)))
  }
  return next()
 })
}
