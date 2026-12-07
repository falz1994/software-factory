import {workerBinding} from './factory-team-runtime-v1.js'
import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {existsSync,readFileSync} from 'node:fs'
import {dirname,isAbsolute,join,relative,resolve,sep} from 'node:path'
import {fileURLToPath} from 'node:url'

// --- Sesión y plano ---
export const cwdOf=agent=>workerBinding(agent)?.repo || agent?.session?.header?.cwd || process.cwd()
export const root=agent=>!!agent && (!!workerBinding(agent) || (!agent.session?.header?.parentSession && !(agent.session?.header?.delegationDepth>0)))

// Prefijo exclusivo por sesión (s-<hash16>-)
export function workPrefix(agent){
 const id=workerBinding(agent)?.parent_id || agent?.session?.header?.id
 if(!id)return undefined
 return 's-'+createHash('sha256').update(id).digest('hex').slice(0,16)+'-'
}

// Reserva cooperativa: .software-factory/owner.json
export function ownerWork(cwd){
 const path=join(cwd,'.software-factory','owner.json')
 if(!existsSync(path))return undefined
 try{const id=JSON.parse(readFileSync(path,'utf8')).work_id;return typeof id==='string'&&id?id:undefined}catch{return undefined}
}
export function activeWork(agent){
 const prefix=workPrefix(agent);if(!prefix)return undefined
 const id=ownerWork(cwdOf(agent))
 return id&&id.startsWith(prefix)?id:undefined
}

// Último reporte aprobado del trabajo inscrito (la frescura completa la verifica factory.py verify)
export function approvedReport(cwd,id){
 if(!id)return false
 try{
  execFileSync('python3',[fileURLToPath(new URL('./factory.py',import.meta.url)),'verify-goal','--repo',cwd,'--work-id',id],{stdio:'pipe',timeout:45000})
  return true
 }catch{return false}
}

// --- Intención declarada por el usuario (stop > limited > work) ---
const modes=new WeakMap()
export function requestMode(text){
 const t=text.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase()
 if(/^(?:\s*)(espera|detente|para|stop|alto)\b|\b(no continues|no sigas)\b/.test(t))return 'stop'
 if(/\b(no (?:hagas|realices) cambios|no modifiques|no cambies|solo (?:revisa|revisar|audita|evalua))\b/.test(t))return 'limited'
 if(/\b(implementa|implementes|trabajes en todos|corrige|arregla|construye|overhaul)\b/.test(t)&&!/no (los? |lo )?(trabajes|implementes|ejecutes)/.test(t))return 'work'
 if(/no (los? |lo )?(trabajes|implementes|ejecutes)|solo (te )?(hice|hago) una pregunta|solo (responde|contesta|documenta|anota|agrega|anade)|(?:anad|anade|agrega|anota|registra).{0,60}pendient|(?:dime|explica|recomienda|que recomiendas|que recomeindas|como podemos|como hacemos|cuales|donde esta|done esta|como entro)\b/.test(t))return 'limited'
 return 'work'
}
export function observe(agent,messages=[]){
 for(const m of messages)if(m.source?.kind==='user'){
  const text=(m.content||[]).filter(b=>b.type==='text').map(b=>b.text).join('\n')
  if(/^\s*(?:background job |Current runtime context\.|<goal_|<system-reminder>|This is an automatically generated checkpoint)/.test(text))continue
  modes.set(agent,requestMode(text))
 }
}
export const modeOf=agent=>modes.get(agent)

// --- Áreas reservadas: escribir ahí exige alcance inscrito ---
const OPEN_AREAS=new Set(['.software-factory','.run','.audit','.cache','.toolchain','.gopath','.npm-cache','.chrome','specs','investigacion','video','shots','data','node_modules','bin'])
const RESERVED_AREAS=new Set(['cmd','internal','deploy','scripts','e2e','.github','judges'])
const RESERVED_ROOT=new Set(['Makefile','go.mod','go.sum','AGENTS.md'])
export function reservedArea(target,cwd){
 if(!target)return false
 let p=String(target).replace(/\\/g,'/')
 if(!isAbsolute(p))p=resolve(cwd,p)
 const rel=relative(resolve(cwd),p)
 if(!rel||rel.startsWith('..')||isAbsolute(rel))return false
 const parts=rel.split(sep)
 if(parts.length===1)return RESERVED_ROOT.has(parts[0])
 if(OPEN_AREAS.has(parts[0]))return false
 if(RESERVED_AREAS.has(parts[0]))return true
 return false
}

const repos=new WeakMap()
export const workRepoOf=agent=>repos.get(agent)||cwdOf(agent)
// Tokeniza rutas entrecomilladas y operadores comunes; no ejecuta ni expande shell.
export function commandWords(command){
 const words=[];let word='',quote='',active=false
 const flush=()=>{if(active)words.push(word);word='';active=false}
 const text=String(command)
 for(let i=0;i<text.length;i++){
  const c=text[i]
  if(c==='\\'&&quote!=="'"&&i+1<text.length){word+=text[++i];active=true;continue}
  if(quote){if(c===quote)quote='';else word+=c;continue}
  if(c==='"'||c==="'"){quote=c;active=true;continue}
  if(c===';'||c==='|'||c==='&'||c==='\n'||c==='>'||c==='<'){
   flush();let op=c
   if(text[i+1]===c&&['|','&','>','<'].includes(c)){op+=c;i++}
   words.push(op);continue
  }
  if(/\s/.test(c)){flush();continue}
  word+=c;active=true
 }
 flush();return words
}
export function executionContext(execution){
 const agent=execution.agent,base=cwdOf(agent),args=execution.arguments||{}
 let dir=resolve(base,args.workdir||base)
 if(execution.name==='bash'){
  const words=commandWords(args.command||'')
  if(words[0]==='cd'&&words[1]&&['&&',';'].includes(words[2]))dir=resolve(dir,words[1])
  const index=words.indexOf('--repo'),repo=index>=0?words[index+1]:words.find(w=>w.startsWith('--repo='))?.slice(7)
  if(repo)dir=resolve(dir,repo.replace(/\$\{?PWD\}?/g,dir))
 }else if(args.file_path||args.path){dir=dirname(resolve(base,args.file_path||args.path))}
 let probe=dir
 while(!existsSync(probe)&&dirname(probe)!==probe)probe=dirname(probe)
 try{dir=execFileSync('git',['-C',probe,'rev-parse','--show-toplevel'],{encoding:'utf8',stdio:'pipe',timeout:5000}).trim()}catch{dir=base}
 const owner=ownerWork(dir),prefix=workPrefix(agent),mine=prefix&&owner?.startsWith(prefix)?owner:undefined
 if(mine)repos.set(agent,dir)
 return {cwd:dir,owner,mine}
}

export function creativeReady(cwd,id){
 const file=join(cwd,'.software-factory','work',id,'scope.json')
 if(!existsSync(file))return true // scopes legados son responsabilidad del evaluador
 try{
  for(const task of JSON.parse(readFileSync(file,'utf8')).tasks||[]){
   if(!task.ui||!task.creative_direction)continue
   const path=resolve(cwd,task.creative_direction)
   if(relative(cwd,path).startsWith('..')||!existsSync(path))return false
   const brief=JSON.parse(readFileSync(path,'utf8'))
   if(!brief.director_session||!Array.isArray(brief.sources)||brief.sources.length<2||!['decisions','desktop','mobile'].every(k=>Array.isArray(brief[k])&&brief[k].length))return false
  }
  return true
 }catch{return false}
}
