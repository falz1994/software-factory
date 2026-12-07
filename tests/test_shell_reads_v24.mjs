import assert from 'node:assert/strict'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {execFileSync} from 'node:child_process'
import {bashReason} from '../factory-stop-guard-v13.js'
import {teamGuardReason} from '../factory-team-guard-v1.js'
import {observe} from '../factory-runtime-v6.js'
import {readonlyShell} from '../factory-shell-read-v1.js'
const yes=[
 'ls -la; echo "---"; ls .software-factory 2>/dev/null; ls handoff 2>/dev/null',
 'python3 /preset/factory.py status --repo "$PWD" 2>&1 | head -60',
 'python3 /preset/factory.py gc --repo "$PWD" --reclaim-hours 6 2>&1 | tail -30',
 'head -c 3000 .software-factory/state.json; echo; ls .git/MERGE_HEAD 2>&1',
 'git -C "$PWD" status --short | head -20; git -C "$PWD" log --oneline -3',
 'sed -n "11,30p" Documentacion/BITACORA-AGENTE.md | head -20'
]
const repo=mkdtempSync(join(tmpdir(),'factory-read-regression-'));execFileSync('git',['-C',repo,'init','-q'])
const agent={session:{header:{id:'read-regression',cwd:repo}}};observe(agent,[{source:{kind:'user'},content:[{type:'text',text:'dime que pendientes tenemos'}]}])
try{for(const c of yes){assert.ok(readonlyShell(c),c);const e={agent,name:'bash',arguments:{command:c,workdir:repo}};assert.equal(teamGuardReason(e),undefined,c);assert.equal(bashReason(e),undefined,c)}}finally{rmSync(repo,{recursive:true,force:true})}
for(const c of ['ls; rm -rf src','echo ok > source.ts','git checkout --ours file.md','git branch --edit-description','git diff --output=src.txt','python3 /preset/factory.py gc --apply','cat $(touch victim)','sed -i s/a/b/ file','rg --pre=./writer pattern .','python3 -c "open(\'a\',\'w\')"'])assert.equal(readonlyShell(c),false,c)
console.log('PASS: diagnósticos reales con redirecciones y tuberías; escrituras y expansiones rechazadas')
