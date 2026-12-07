// DSH 0.2.x: dsh-agent-presets (escaneo de agent.cordis.yml) se retiró; los presets son
// filas @deepseek-ai/dsh-agent-preset. La fuente de verdad es la composición del perfil:
// `dsh --profile web --dump-config`. Este test verifica sobre ella que Software Factory
// conserve la compactación 20 % / retención 5 % / 1 reintento, /compact, el pruner y los
// plugins de la fábrica.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {join} from 'node:path';
const runtimeRoot=process.env.DSH_RUNTIME_ROOT;
if(!runtimeRoot){console.log('SKIP: define DSH_RUNTIME_ROOT para apuntar al runtime activo de DSH');process.exit(0)}
const root=join(runtimeRoot,'node_modules');
const yaml=await import(root+'/js-yaml/index.js');
const {entryListSchema}=await import(root+'/@deepseek-ai/cordis-plugin-include/lib/index.js');
const {evaluate,isJsExpr}=await import(root+'/@deepseek-ai/cordis-plugin-loader/lib/index.js');
const rows=yaml.load(execFileSync('dsh',['--profile','web','--dump-config'],{encoding:'utf8',stdio:['ignore','pipe','pipe'],timeout:120000}),{schema:entryListSchema});
const all=[];// rows: el dump ya compone los `insert:` como filas sueltas (sin bloque insert).
const visit=row=>{
 if(Array.isArray(row)){row.forEach(visit);return}
 const out={...row};
 if(isJsExpr(out.disabled))out.disabled=Boolean(evaluate({get:()=>undefined},out.disabled.__jsExpr));
 if(Array.isArray(out.insert))out.insert.forEach(visit);
 if(Array.isArray(out.config))out.config.forEach(visit);
 else if(out.config?.plugins)out.config={...out.config,plugins:out.config.plugins.map(plugin=>{
  const copy={...plugin};
  if(isJsExpr(copy.disabled))copy.disabled=Boolean(evaluate({get:()=>undefined},copy.disabled.__jsExpr));
  return copy;
 })};
 all.push(out);
};
rows.forEach(visit);
const preset=all.find(row=>row.id==='preset-software-factory');
assert.ok(preset,'Software Factory se declara como fila @deepseek-ai/dsh-agent-preset');
assert.equal(preset.name,'@deepseek-ai/dsh-agent-preset');
const plugins=preset.config.plugins,ids=plugins.map(plugin=>plugin.id);
for(const id of ['factory-prompt','factory-goal-guard','factory-stop-guard','factory-orchestrator','standard-selective-memory','standard-video-handoff'])assert.ok(ids.includes(id),'conserva '+id);
assert.ok(!all.some(row=>row.id==='factory-standard'),'la fila heredada factory-standard (0.1.x) no reaparece');
const compaction=plugins.find(plugin=>plugin.id==='compaction');
assert.ok(compaction,'grupo de compactación presente');
const basic=compaction.config.find(plugin=>plugin.id==='compaction-basic');
assert.deepEqual({...basic.config},{auto:true,thresholdRatio:.2,retainRatio:.05,compactionRetries:1});
const compactionIds=compaction.config.map(plugin=>plugin.id);
assert.ok(compactionIds.includes('command-compact'));assert.ok(compactionIds.includes('tool-result-pruner'));
console.log('PASS: composición 0.2.x de Software Factory conserva su composición, compactación 20 %, retención 5 %, pruner y /compact');
