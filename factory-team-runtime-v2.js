import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {existsSync,readFileSync} from 'node:fs'
import {dirname,join,resolve} from 'node:path'
const mains=new WeakMap()
export function teamMain(agent){
 if(mains.has(agent))return mains.get(agent)
 const cwd=agent?.session?.header?.cwd
 if(!cwd)return undefined
 try{
  const common=execFileSync('git',['-C',cwd,'rev-parse','--path-format=absolute','--git-common-dir'],{encoding:'utf8',stdio:'pipe',timeout:5000}).trim()
  const main=dirname(common);mains.set(agent,main);return main
 }catch{return undefined}
}
export function teamState(agent){
 const main=teamMain(agent)
 if(!main)return undefined
 const owner=agent?.session?.header?.parentSession||agent?.session?.header?.id
 if(!owner)return undefined
 const root=join(main,'.software-factory/orchestration')
 const key=createHash('sha256').update(owner).digest('hex')
 let path=join(root,'sessions',key,'state.json')
 if(!existsSync(path)){
  const legacy=join(root,'state.json')
  if(!existsSync(legacy))return undefined
  const prior=JSON.parse(readFileSync(legacy,'utf8'))
  if(prior.owner!==owner)return undefined
  path=legacy
 }
 const state=JSON.parse(readFileSync(path,'utf8'))
 if(state.version!==1)throw Error('Registro de equipo inválido; recuperar su evidencia.')
 return state.closed?undefined:state
}
export function workerBinding(agent){
 const state=teamState(agent),id=agent?.session?.header?.id
 if(!state||!id||state.owner===id)return undefined
 const task=state.tasks.find(t=>t.child_id===id)
 if(!task)return undefined
 if(agent.session.header.parentSession!==state.owner)throw Error('La vinculación del ejecutor no coincide con su padre.')
 return {...task,parent_id:state.owner,main_repo:state.main_repo,paused:state.paused}
}
export function teamChild(agent,state=teamState(agent)){
 return !!state&&agent?.session?.header?.parentSession===state.owner
}
export function inside(base,target){const b=resolve(base),p=resolve(target);return p===b||p.startsWith(b+'/')}
export function covered(path,specs){return specs.some(s=>path===s||(s.endsWith('/')&&path.startsWith(s)))}
