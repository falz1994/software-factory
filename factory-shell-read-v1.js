import {commandWords} from './factory-runtime-v6.js'
// Cooperative read classification. Unknown options stay denied; no arbitrary shell/Python.
function ghRead(words){
 let at=1
 if(words[at]==='--version'||words[at]==='--help')return words.length===2
 if(['--repo','-R'].includes(words[at]))at+=2
 const pair=words.slice(at,at+2).join(' ')
 if(!['run list','run view','run watch','workflow list','workflow view','repo view','auth status'].includes(pair))return false
 if(pair==='auth status')return words.slice(at+2).every((word,i,tail)=>['--active'].includes(word)||(['--hostname','-h'].includes(word)&&!!tail[i+1])||(i>0&&['--hostname','-h'].includes(tail[i-1])))
 if(pair==='run watch'&&!/^\d+$/.test(words[at+2]||''))return false
 const flags=new Set(['--log','--log-failed','--verbose','--active','--all','--show-scopes','--exit-status','--yaml','-y','--compact'])
 const values=new Set(['--repo','-R','--json','--jq','-q','--limit','-L','--branch','-b','--commit','--workflow','-w','--status','-s','--event','-e','--job','-j','--attempt','-a','--hostname','-h','--user','-u','--interval','-i'])
 for(let i=at+2;i<words.length;i++){
  const word=words[i],flag=word.split('=')[0]
  if(!word.startsWith('-'))continue
  if(flags.has(word))continue
  if(!values.has(flag))return false
  if(!word.includes('=')&&!words[++i])return false
 }
 return true
}
function curlRead(words){
 let urls=0
 const values=new Set(['--max-time','-m','--connect-timeout','--retry','--retry-delay','--write-out','-w','--user-agent','-A','--header','-H'])
 for(let i=1;i<words.length;i++){
  const word=words[i],flag=word.split('=')[0]
  if(/^https?:\/\//.test(word)){urls++;continue}
  if(['--silent','--show-error','--fail','--fail-with-body','--location','--head','--compressed'].includes(word)||/^-[sSfLIf]+$/.test(word))continue
  if(values.has(flag)){
   const value=word.includes('=')?word.slice(word.indexOf('=')+1):words[++i]
   if(!value||value.startsWith('@')||(/header/.test(flag)||flag==='-H')&&value.includes('@'))return false
   continue
  }
  if(['--request','-X','--output','-o'].includes(flag)){
   const value=word.includes('=')?word.slice(word.indexOf('=')+1):words[++i]
   if(['--request','-X'].includes(flag)?!['GET','HEAD'].includes(value):value!=='/dev/null')return false
   continue
  }
  return false
 }
 return urls>0
}
export function readonlyShell(command){
 if(/[\x60]|\$\(|<\(|>\(/.test(command))return false
 const clean=command.replace(/\b2\s*>\s*&\s*1\b/g,' ').replace(/(?:\b[012])?>\s*\/dev\/null(?=\s|$|[;|&])/g,' ')
 const words=commandWords(clean);let segment=[];const segments=[]
 for(const w of words){if([';','&&','||','|','\n'].includes(w)){if(segment.length)segments.push(segment);segment=[]}else segment.push(w)}
 if(segment.length)segments.push(segment)
 if(!segments.length)return false
 return segments.every(w=>{
  if(w.some(x=>['>','>>','<','&'].includes(x)))return false
  if(w[0]==='cd')return w.length===2
  if(['ls','pwd','cat','head','tail','wc','echo','grep','rg','sha256sum'].includes(w[0]))return !w.includes('--pre')&&!w.some(x=>x.startsWith('--pre='))
  if(w[0]==='gh')return ghRead(w)
  if(w[0]==='curl')return curlRead(w)
  if(w[0]==='sed')return !w.some(x=>x==='-i'||x.startsWith('-i')||x.startsWith('--in-place'))&&w.includes('-n')&&w.slice(1).filter(x=>!x.startsWith('-'))[0]?.match(/^[0-9,$p-]+$/)
  if(w[0]==='git'){
   let i=1;while(w[i]==='-C'){i+=2}
   return ['status','diff','log','show','rev-parse','rev-list','ls-files','ls-remote','branch','merge-base'].includes(w[i])&&!(w[i]==='branch'&&w.slice(i+1).some(x=>!['-a','-r','--list','--show-current'].includes(x)))&&!w.some(x=>['--ext-diff','--textconv','--output','-D','-d','-m','-M'].includes(x)||x.startsWith('--output=')||x==='--upload-pack'||x.startsWith('--upload-pack=')||x==='--exec'||x.startsWith('--exec='))
  }
  if(w[0]==='python3'&&/(?:^|\/)factory\.py$/.test(w[1]||''))return ['status','check','fingerprint','estimate','usage','metrics','watch','verify','verify-goal','prepare','resume-state','next','judge'].includes(w[2])||(w[2]==='gc'&&!w.includes('--apply'))
  return false
 })
}
