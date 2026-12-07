import {readonlyShell} from './factory-shell-read-v1.js'
import {fileURLToPath} from 'node:url'
const factoryCli=fileURLToPath(new URL('./factory.py',import.meta.url))
// v9 (27-nov, lecciones del buscador IA): candados v8 intactos + (1) los
// comandos nuevos de factory.py se clasifican (audit-data lectura; test y
// publish mutantes con work-id propio), (2) gate de piloto: un contrato que
// declara rollout_gate no puede publicar sin veredicto PASS y vigente (≤72 h)
// del archivo de veredicto que declara, y (3) el resumen de sesión menciona
// publish/test/audit-data/golden-add. Sin cambios en lo demás.
import {root,cwdOf,activeWork,modeOf,workPrefix,ownerWork,approvedReport,reservedArea,observe,executionContext,creativeReady} from './factory-runtime-v6.js'
import {isAbsolute,join,relative,resolve} from 'node:path'
import {existsSync,readdirSync,readFileSync,realpathSync,statSync} from 'node:fs'
export const name='software-factory-stop-guard'
const installed=new WeakSet()

const PUBLISH_RE=/(git\s+push|gh\s+workflow\s+run|gh\s+release\s+create|todopos-deploy|deploy\/(?:deploy|setup-vps|rollback)\.sh|setup-vps\.sh)/
const COMMIT_RE=/git\s+(commit|amend)/
const WRITE_MARK_RE=/(sed\s+(?:-i|--in-place)|\btee\s+|\btouch\s+|\binstall\s+|\bcp\s+|\bmv\s+|\brm\s+|cat\s+>{1,2}\s*\S|>>?\s*[\w./"'@%-]|python3?\s+(?:-c|-|<<)|write_text\(|open\([^)]*['"]w['"])/
// Despliegue real vs consulta de despliegue (ronda 8): status/logs/health/
// verify-backup/list/help/version son de solo lectura y no cierran la puerta.
const DEPLOY_READONLY=new Set(['status','logs','health','verify-backup','list','help','version'])
function deploysProduction(command){
 if(!PUBLISH_RE.test(command))return false
 const sub=[...command.matchAll(/todopos-deploy\s+([A-Za-z_-]+)/g)].map(m=>m[1])
 return sub.length?sub.some(s=>!DEPLOY_READONLY.has(s)):true
}
// Destinos de escritura de un heredoc de python (ronda 8): literales en
// open()/write_text() y variables asignadas con ruta literal antes de open(var).
const SCRATCH_RE=/^(?:\.software-factory|\.run|\.audit|\.cache|\.toolchain|\.gopath|\.npm-cache|\.chrome|data|shots|video|node_modules)(?:\/|$)/
function heredocWriteTargets(command){
 const vars={}
 for(const m of command.matchAll(/(?:^|[(\s;,&|])([\w.]+)\s*=\s*["']([^"']+)["']/g))vars[m[1]]=m[2]
 const targets=[]
 for(const m of command.matchAll(/\bopen\(\s*["']([^"']+)["']/g))targets.push(m[1])
 for(const m of command.matchAll(/\bopen\(\s*([A-Za-z_][\w.]*)\s*[,)]/g)){const v=vars[m[1]];targets.push(v===undefined?'?':v)}
 for(const m of command.matchAll(/\.write_text\(\s*["']([^"']+)["']/g))targets.push(m[1])
 for(const m of command.matchAll(/os\.(?:replace|rename)\(\s*["']([^"']+)["'](?:\s*,\s*["']([^"']+)["'])?/g)){targets.push(m[1]);if(m[2])targets.push(m[2])}
 for(const m of command.matchAll(/shutil\.(?:copy|copytree|move)\(\s*["']([^"']+)["'](?:\s*,\s*["']([^"']+)["'])?/g)){targets.push(m[1]);if(m[2])targets.push(m[2])}
 return targets
}

function codeWriteTargets(command,cwd){
 if(!WRITE_MARK_RE.test(command))return false
 for(const p of (command.match(/\/home\/[\w.@/-]+/g)||[]))if(reservedArea(p,cwd))return true
 // Objetos directos de escritura: redirecciones, tee, touch, cat >
 for(const m of command.matchAll(/(?:>>?|tee\s+(?:-a\s+)?|touch\s+|cat\s+>{1,2}\s+)\s*["']?([\w./@%-]+)/g)){
  const t=m[1]
  if(!t||t.startsWith('-')||t.startsWith('/'))continue
  if(reservedArea(join(cwd,t),cwd))return true
 }
 // cp / mv / install: el destino es el último operando
 for(const m of command.matchAll(/\b(?:cp|mv|install)\b((?:\s+-{1,2}[\w-]+)*)\s+([^\n;|&]+?)(?=\s*(?:$|[;|&]))/g)){
  const args=m[2].trim().split(/\s+/).map(x=>x.replace(/^["']+|["']+$/g,''))
  const target=args[args.length-1]
  if(target&&!target.startsWith('-')&&!target.startsWith('/')&&!target.includes('*')&&reservedArea(join(cwd,target),cwd))return true
 }
 // sed -i: el archivo es el operando posterior al script
 for(const m of command.matchAll(/sed\s+(?:-i|--in-place)\s+(?:"[^"]*"|'[^']*'|\S+)\s+([\w./@%-]+)/g)){
  const t=m[1]
  if(t&&!t.startsWith('-')&&!t.startsWith('/')&&reservedArea(join(cwd,t),cwd))return true
 }
 // Heredocs de python y scripts embebidos (ronda 8): por DESTINO. Se permite
 // escribir solo en control de fábrica y scratch; todo otro destino (specs
 // incluido) exige la herramienta write/edit, que deja rastro auditable.
 if(/python3?\s+(?:-c|-|<<)/.test(command)||/write_text\(|open\([^)]*['"]w['"]/.test(command)){
  const writeOp=/\bopen\([^)]*['"][wax]['"]|\.write_text\(|\.write\(|shutil\.|os\.(?:remove|unlink|replace|rename)\(|json\.dump\(/.test(command)
  if(!writeOp)return false
  const targets=heredocWriteTargets(command)
  if(!targets.length||targets.includes('?'))return true
  for(const t of targets){
   if(reservedArea(join(cwd,t),cwd))return true
   const rel=relative(resolve(cwd),resolve(join(cwd,t)))
   if(rel.startsWith('..')||isAbsolute(rel))return true
   if(!SCRATCH_RE.test(rel.replace(/\\/g,'/')))return true
  }
  return false
 }
 for(const f of ['Makefile','go.mod','go.sum','AGENTS.md']){
  if(new RegExp('(?:sed\\s+(?:-i|--in-place)[^\\n]*|>{1,2}\\s*|tee\\s+(?:-a\\s+)?|cp\\s+[^\\n]*\\s|mv\\s+[^\\n]*\\s)'+f.replace(/\./g,'\\.')) .test(command))return true
 }
 return false
}

// Protege controles sellados frente a modificaciones directas accidentales.
// La fábrica sigue siendo responsable de sus propias escrituras y auditoría.
const CONTROL_PATH_RE=/(?:^|[\s"'=\/])\.software-factory\/(?:work\/[^/\s"']+\/)?(?:backlog(?:\/[^\s"']*)?|orchestration(?:\/[^\s"']*)?|scope\.json|scope-history(?:\/[^\s"']*)?|report\.json|runs(?:\/[^\s"']*)?|preflight(?:\/[^\s"']*)?|baselines(?:\/[^\s"']*)?|baseline\.json|baseline-test-revision\.json|baseline-test-revisions(?:\/[^\s"']*)?|owner\.json)(?:$|[\s"';|&])/;
function protectedControlPath(path){
 const p=String(path||'').replace(/\\/g,'/')
 return CONTROL_PATH_RE.test(p)
}
function directControlMutation(command,workdir){
 // Redirecciones de descriptores y descarte de stderr no mutan evidencia.
 command=command.replace(/\b[012]?>&[012]|\b[012]?>\s*\/dev\/null/g,'')
 // Una redirección simple a un destino externo tampoco modifica el origen.
 const copyOut=command.match(/^\s*cat\s+[^\s;&|<>`$()]+\s*>{1,2}\s*([^\s;&|<>`$()]+)\s*$/)
 if(copyOut){
  const target=copyOut[1].replace(/^[\"']+|[\"']+$/g,'')
  if(!protectedControlPath(target)&&!protectedControlPath(resolve(workdir||'.',target)))return false
 }
 // Una copia simple desde evidencia a un respaldo es lectura del origen.
 // Opciones de destino especiales o shell compuesto no se consideran copia simple.
 if(/^\s*cp\s+/.test(command)&&!/[;&|<>`$()\n]/.test(command)&&!/(?:^|\s)(?:-t|--target-directory)(?:\s|=)/.test(command)){
  const args=command.trim().split(/\s+/);const target=(args.at(-1)||'').replace(/^[\"']+|[\"']+$/g,'')
  if(!protectedControlPath(target)&&!protectedControlPath(resolve(workdir||'.',target)))return false
 }
 const write=/(?:\brm\s+|\bmv\s+|\bcp\s+|\binstall\s+|\bsed\s+(?:-i|--in-place)|\btee\s+|\btruncate\s+|\bfind\b[^\n]*-delete|>{1,2}\s*|\.write_text\(|\.unlink\(|os\.(?:remove|unlink)\(|shutil\.rmtree\(|open\([^)]*["'](?:w|a|x)["'])/;
 if(!write.test(command))return false
 if(CONTROL_PATH_RE.test(command))return true
 const nested=/\.software-factory\/(?:work\/[^/\s'"]+\/?)?$/.test(String(workdir||'').replace(/\\/g,'/')) || /\bcd\s+["']?[^;&|]*\.software-factory(?:\/work\/[^\s;&|"']+)?["']?\s*(?:&&|;)/.test(command)
 if(nested && /\b(?:orchestration(?:\/[^\s"']*)?|scope\.json|scope-history|owner\.json|report\.json|runs)\b/.test(command))return true
 // No permitir eliminar el contenedor completo de pruebas/alcances.
 return /\b(?:rm|mv)\s+[^\n;&|]*\.software-factory(?:\/work(?:\/[^/\s"';|&]+)?)?(?:\s|["';|&]|$)/.test(command)
}
// v8: el mensaje sellado ahora dice el comando oficial según el archivo tocado.
const CONTROL_MSG='Los alcances, reservas y reportes de Software Factory son evidencia sellada: no los edites ni elimines directamente; usa los comandos oficiales de la fábrica.'
function sealedMsg(target){
 const p=String(target||'').replace(/\\/g,'/')
 if(/contract\.json(?:$|[/"'])/.test(p))return 'El contrato se sella con la fábrica, no a mano: para inscribir un trabajo nuevo escribe un contract.json limpio (ejemplo: contract.example.json) y ejecuta factory.py init-scope --work-id <id> --repo <repo>; para cambiar el alcance de un trabajo YA inscrito usa factory.py revise-scope --work-id <id> --reason "motivo". Nunca reescribas un contrato ya sellado.'
 if(/scope\.json|scope-history/.test(p))return 'El estado sellado del alcance no se edita a mano: consulta con factory.py status --repo <repo> --work-id <id>, cambia el alcance con factory.py revise-scope --work-id <id> --reason "motivo", y si el estado se perdió restaura con factory.py restore-scope --work-id <id>.'
 if(/report\.json|runs(?:\/|$)/.test(p))return 'El reporte lo escribe factory.py evaluate: no lo edites ni lo borres. Consulta con factory.py status --repo <repo> --work-id <id>; para registrar evidencia posterior usa factory.py annotate --work-id <id> --task <T-> --state <estado> --note "texto".'
 if(/owner\.json/.test(p))return 'La reserva la gestiona la fábrica: libérala con factory.py end-work --work-id <id> (dueño) o factory.py gc --reclaim-hours N --apply (huérfana de N horas).'
 if(!p)return 'Los contenedores de trabajo de Software Factory (scope, reportes, runs, reservas) no se eliminan a mano: cierra el trabajo con factory.py end-work --work-id <id>, cancela evaluaciones con factory.py cancel --work-id <id> y limpia huérfanas con factory.py gc --reclaim-hours N --apply. Si el estado sellado se perdió, restaura con factory.py restore-scope --work-id <id>.'
 return CONTROL_MSG
}


// v9: gate de piloto para unidades de rollout. Si el contrato del trabajo
// declara rollout_gate (ruta relativa a un JSON de veredicto), publicar exige
// status 'pass' y un veredicto con ≤72 h; el FAIL del piloto sí bloquea.
export function rolloutGateBlocked(cwd,workId){
 if(!workId)return undefined
 const contractPath=join(cwd,'.software-factory','work',workId,'contract.json')
 let contract=null
 try{contract=JSON.parse(readFileSync(contractPath,'utf8'))}catch{return undefined}
 if(contract.rollout_gate==null)return undefined
 const gate=typeof contract.rollout_gate==='string'?contract.rollout_gate.trim():''
 if(!gate||isAbsolute(gate))return 'rollout_gate debe ser una ruta relativa dentro del repositorio.'
 const verdictPath=resolve(cwd,gate)
 let verdict
 try{
  const actual=relative(realpathSync(cwd),realpathSync(verdictPath))
  if(actual==='..'||actual.startsWith('../')||isAbsolute(actual))return 'rollout_gate debe apuntar dentro del repositorio.'
  verdict=JSON.parse(readFileSync(verdictPath,'utf8'))
 }catch{
  return 'La unidad declara rollout_gate ('+gate+') y el veredicto no se puede leer: corre el piloto que escribe ese archivo antes de publicar. La evaluación de fábrica no sustituye al piloto de rollout.'
 }
 if(verdict.status!=='pass')
  return 'La unidad declara rollout_gate ('+gate+') y el veredicto del piloto es '+String(verdict.status)+': no se amplía tráfico con FAIL. Razones: '+JSON.stringify(verdict.reasons||[]).slice(0,300)+'. Corrige, vuelve a correr el piloto y reevalúa.'
 let ageMs=0
 try{ageMs=Date.now()-Math.floor(statSync(verdictPath).mtimeMs)}catch{ageMs=Infinity}
 if(ageMs<0||ageMs>72*3600*1000)
  return 'La unidad declara rollout_gate ('+gate+') pero el veredicto PASS tiene fecha futura o más de 72 h: vuelve a correr el piloto contra producción y reevalúa antes de publicar.'
 return undefined
}

function inscriptionMsg(cwd,prefix){
 return 'Implementación sin alcance inscrito: escribe .software-factory/work/'+(prefix||'<prefijo>')+'<nombre>/contract.json (criterios verificables + pruebas argv) y ejecuta factory.py init-scope --work-id <id> --repo '+cwd+' ANTES de escribir código. Si el pedido era una consulta, responde y termina.'
}

export function writeReason(execution){
 const agent=execution.agent
 if(!root(agent))return undefined
 if(execution.name!=='write'&&execution.name!=='edit')return undefined
 const {cwd,mine,owner}=executionContext(execution)
 const target=execution.arguments?.file_path||execution.arguments?.path||''
 if(target&&protectedControlPath(resolve(execution.arguments?.workdir||cwd,target)))return sealedMsg(target)
 if(!target||!reservedArea(target,cwd))return undefined
 const mode=modeOf(agent)
 if(mode==='stop')return 'El usuario pidió parar: no escribas código; responde al pedido y termina.'
 if(mode==='limited')return 'El pedido actual es consulta o anotación: no implementes código.'
 if(mine)return creativeReady(cwd,mine)?undefined:'Primero delega al DIRECTOR CREATIVO ARTÍSTICO y guarda el brief investigado creative_direction del contrato; luego implementa la pantalla ancla.'
 if(owner)return 'La reserva '+owner+' en esta carpeta está registrada en .software-factory/owner.json y NO pertenece al prefijo de esta sesión. No edites ni commites sobre ella: usa un checkout/worktree aparte o pide end-work al dueño. Si es de una sesión anterior reanudada y parece huérfana, diagnostícala y libérala con factory.py gc --reclaim-hours N --repo '+cwd+' --apply.'
 if(mode==='limited')return 'El pedido actual es consulta o anotación: no implementa. Documenta en specs/backlog.md y termina.'
 return inscriptionMsg(cwd,workPrefix(agent))
}

// v8: localiza un trabajo inscrito por ESTA sesión aunque el comando se
// ejecute desde otra carpeta (repo principal vs checkout). Búsqueda superficial:
// <repo>/.software-factory/owner.json (ya lo cubre ownerWork), <repo>/*/.software-factory/owner.json
// y <repo>/.software-factory/checkouts/*/.software-factory/owner.json.
function findRegisteredWork(agent,base){
 const prefix=workPrefix(agent)
 if(!prefix)return undefined
 const dirs=[base,join(base,'.software-factory','checkouts')]
 for(const root of dirs){
  let entries=[]
  try{entries=readdirSync(root,{withFileTypes:true})}catch{continue}
  for(const e of entries){
   if(!e.isDirectory()||e.name.startsWith('.'))continue
   const probe=join(root,e.name,'.software-factory','owner.json')
   if(!existsSync(probe))continue
   try{
    const id=JSON.parse(readFileSync(probe,'utf8')).work_id
    if(typeof id==='string'&&id.startsWith(prefix))return {id,dir:join(root,e.name)}
   }catch{}
  }
 }
 return undefined
}

export function bashReason(execution){
 const agent=execution.agent
 if(!root(agent)||execution.name!=='bash')return undefined
 if(!execution.agent?.session?.header?.parentSession&&readonlyShell(execution.arguments?.command||''))return
 const command=execution.arguments?.command||''
 if(!command)return undefined
 if(directControlMutation(command,execution.arguments?.workdir))return sealedMsg((command.match(CONTROL_PATH_RE.source)||[])[0]||'')
 const {cwd,mine,owner}=executionContext(execution)
 const mode=modeOf(agent)

 // 1) Comandos de fábrica: consultas de diagnóstico libres;
 // acciones mutantes exigen --work-id exclusivo de esta sesión.
 const invocation=command.match(/(?:^|[;&|\n])\s*(?:python3?\s+)?["']?(?:[\w./-]*\/)?factory\.py["']?\s+(status|check|fingerprint|estimate|usage|metrics|watch|gc|init-scope|revise-scope|restore-scope|end-work|cancel|annotate|evaluate|verify-goal|verify|audit-data|test|publish)\b/)
 if(invocation&&!/--help\b/.test(command)){
  const action=invocation[1]
  const readonlyCmd=['status','check','fingerprint','estimate','usage','metrics','watch','gc','audit-data'].includes(action)
  if(!readonlyCmd){
   if(['stop','limited'].includes(mode)&&!/\b(?:end-work|cancel|annotate)\b/.test(command))
    return 'El pedido actual es pregunta, documentación o una orden de parar. Responde o registra los pendientes y termina; no ejecutes fábrica, migraciones ni reparaciones del gate para este pedido.'
   const prefix=workPrefix(agent)
   const id=command.match(/--work-id(?:=|\s+)["']?([A-Za-z0-9_-]+)/)?.[1]
   if(!prefix||!id?.startsWith(prefix))
    return 'La fábrica requiere --work-id exclusivo de esta sesión (prefijo '+(prefix||'no disponible')+'). No uses ni migres el contrato compartido de otra sesión.'
  }
 }

 // 2) Orden de parar: ni publicar (las consultas de despliegue no cuentan).
 if(['stop','limited'].includes(mode)&&deploysProduction(command))
  return 'El usuario pidió parar: no publiques ni despliegues; responde al pedido y termina.'

 // 3) Puerta de cierre: publicar exige reporte aprobado del trabajo inscrito.
 if(deploysProduction(command)){
  if(mine){
   if(!approvedReport(cwd,mine))
    return 'El trabajo '+mine+' está inscrito pero su reporte NO está aprobado y vigente sobre '+cwd+'. Estado exacto y causa: factory.py status --repo '+cwd+' --work-id '+mine+'. Si commiteaste después de evaluar, reevalúa sobre el commit: factory.py evaluate --global --work-id '+mine+' --repo '+cwd+'. Si el árbol de '+cwd+' tiene archivos ajenos sin commitear, verifica si la unidad se inscribió en un checkout limpio y publica desde ese checkout. No publiques con evaluación pendiente, fallida o vencida.'
   const gateMsg=rolloutGateBlocked(cwd,mine)
   if(gateMsg)return gateMsg
  }else{
   const reg=findRegisteredWork(agent,cwd)
   if(reg)return 'El push desde '+cwd+' no lleva el reporte aprobado de tu trabajo: está inscrito en '+reg.dir+' (work-id '+reg.id+'). Publica desde esa carpeta (cd '+reg.dir+' && git push ...) o ejecuta la evaluación de fábrica contra ella: factory.py evaluate --global --work-id '+reg.id+' --repo '+reg.dir+'.'
   if(mode!=='limited')return 'Publicar (push/deploy) exige un trabajo inscrito con reporte aprobado EN ESTA carpeta: init-scope --work-id <id> --repo '+cwd+' + evaluate --global + verify-goal. Si el trabajo ya está aprobado en otro checkout, publica desde ese checkout. Si es solo documentación, termina el turno antes de publicar.'
  }
 }

 // 4) Reserva ajena: no commites encima.
 if(COMMIT_RE.test(command)&&owner&&!mine&&mode!=='limited')
  return 'La reserva '+owner+' en esta carpeta es de otra sesión (ver .software-factory/owner.json): no commites encima. Usa un checkout/worktree aparte, o si es una reserva huérfana de una sesión anterior liberala con factory.py gc --reclaim-hours N --repo '+cwd+' --apply.'

 // 5) Commits de implementación exigen inscripción.
 if(COMMIT_RE.test(command)&&!mine&&!owner&&(mode==='work'||!mode))
  return 'Commit de implementación sin alcance inscrito: primero contract.json + factory.py init-scope --work-id <id> --repo '+cwd+'; el commit entra después. Si es documentación, dilo explícitamente.'

 if(mine&&codeWriteTargets(command,cwd)&&!creativeReady(cwd,mine))return 'Antes de implementar UI, delega al DIRECTOR CREATIVO ARTÍSTICO y guarda el brief creative_direction con investigación y decisiones desktop/móvil.'

 // 6) Puerta de inscripción: escribir código exige alcance sellado.
 if(codeWriteTargets(command,cwd)&&(!mine||['stop','limited'].includes(mode))){
  if(mode==='stop')return 'El usuario pidió parar: no modifiques código; responde y termina.'
  if(owner)return 'La reserva '+owner+' no pertenece a esta sesión: usa una copia de trabajo aparte; no edites sobre su reserva. Si es huérfana de una sesión anterior, liberala con factory.py gc --reclaim-hours N --repo '+cwd+' --apply.'
  if(mode==='limited')return 'El pedido actual es consulta o anotación: no implementa. Documenta en specs/backlog.md y termina.'
  return inscriptionMsg(cwd,workPrefix(agent))
 }
 return undefined
}

export function apply(ctx){
 ctx.on('agent/pre-step',({agent,messages},next)=>{
  if(root(agent)){
   if(!installed.has(agent)){
    installed.add(agent)
    agent.ctx.inject(['tools','systemPrompt'],scope=>{
     scope.tools.guard(execution=>writeReason(execution)||bashReason(execution))
     const prefix=workPrefix(agent)
     scope.systemPrompt.section({name:'preset:software-factory-work',order:111,text:'CONTROLES DE ESTA SESIÓN: si hay una implementación autorizada, usa --work-id '+(prefix?prefix+'<nombre-corto-del-trabajo>':'<ID-no-disponible: no actives la fábrica>')+' en todos los comandos de fábrica. Contrato: .software-factory/work/<work-id>/contract.json. Publicar (git push, deploy) exige evaluate --global y verify-goal aprobados para ese work-id. Escribir código sin alcance inscrito está bloqueado. Estado: python3 '+factoryCli+' status --repo <repo>. Espera de evaluaciones: factory.py watch --work-id <id>. Archivos sellados → comando oficial: contract.json → init-scope (nuevo) o revise-scope (cambiar alcance); scope.json/scope-history → status (ver) o restore-scope (restaurar); report.json/runs → status (ver) o annotate (evidencia); owner.json → end-work o gc. NO edites ninguno a mano. Antes de un push revisa con status que el commit coincide con la última evaluación; si commiteaste después de evaluar, reevalúa sobre el commit. Edita archivos solo con las herramientas write/edit y SIEMPRE después de leerlos: si el guard dice "file has not been read" o "file changed since it was read", lee el archivo completo y reintenta; no uses sed -i ni heredocs para esquivarlo. Publicar con todas las validaciones: factory.py publish --work-id <id> --repo <checkout> [--branch main] (nunca fuerza). Desarrollo barato: factory.py test --work-id <id> (pruebas sin jueces ni reporte). Datos: factory.py audit-data --repo <repo> (inventario y drift de fuentes; gate con --fail-on-violation) y factory.py golden-add --set <ruta> --q "..." --group <grupo> (toda queja real del dueño entra al set dorado). Mantenimiento de locks/reservas/checkouts: factory.py gc (libera huérfanas con gc --reclaim-hours N --apply). Preguntas y anotaciones de pendientes terminan sin evaluar ni migrar contratos.'})
    })
   }
   observe(agent,messages||[])
  }
  return next()
 })
}
