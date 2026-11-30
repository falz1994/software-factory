// Tests del stop-guard v9: clasificación de los comandos nuevos de factory.py
// (audit-data lectura; test y publish mutantes con work-id propio) y gate de
// piloto para contratos con rollout_gate. Los candados v8 se re-verifican.
// Uso: node tests/test_guards_v9.mjs   (desde el directorio del preset)
import {observe} from '../factory-runtime-v6.js'
import {writeReason, bashReason, rolloutGateBlocked} from '../factory-stop-guard-v9.js'
import {createHash} from 'node:crypto'
import {mkdirSync, writeFileSync} from 'node:fs'
import {mkdtempSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'

const cwd = mkdtempSync(join(tmpdir(), 'factory-guards-v9-'))
mkdirSync(join(cwd, '.software-factory'), {recursive: true})
const sessionId = 'test-session-v9'
const prefix = 's-' + createHash('sha256').update(sessionId).digest('hex').slice(0, 16) + '-'
const agent = {session: {header: {cwd, id: sessionId}}}
const setMode = t => observe(agent, [{source: {kind: 'user'}, content: [{type: 'text', text: t}]}])
const run = (name, args) => name === 'bash' ? bashReason({agent, name: 'bash', arguments: args}) : writeReason({agent, name, arguments: args})
let pass = 0, fail = 0
const check = (label, got, expect) => {
  const ok = expect ? !!got : !got
  if (ok) pass++
  else { fail++; console.log('FAIL | ' + label + (got ? ' → ' + String(got).slice(0, 160) : ' (permitido, se esperaba bloqueo)')) }
}

// --- clasificación de comandos nuevos en modo work ---
setMode('implementa el fix del checkout')
check('audit-data sin work-id permitido (lectura)', run('bash', {command: `python3 factory.py audit-data --repo ${cwd}`}), false)
check('audit-data con --work-id propio permitido', run('bash', {command: `python3 factory.py audit-data --repo ${cwd} --work-id ${prefix}x`}), false)
check('test con work-id ajeno bloqueado', run('bash', {command: 'python3 factory.py test --work-id s-otra-sesion-x --repo ' + cwd}), true)
check('publish con work-id ajeno bloqueado', run('bash', {command: 'python3 factory.py publish --work-id s-otra-sesion-x --repo ' + cwd}), true)
check('test sin work-id bloqueado', run('bash', {command: 'python3 factory.py test --repo ' + cwd}), true)
check('test con work-id propio permitido', run('bash', {command: `python3 factory.py test --work-id ${prefix}itera --repo ${cwd}`}), false)

// --- candados v8 siguen vivos ---
check('push sin reporte aprobado bloqueado', run('bash', {command: 'git push origin HEAD:main'}), true)
check('scope.json sellado no se toca', run('bash', {command: `python3 - <<'PY'\nopen('${cwd}/.software-factory/work/${prefix}x/scope.json','w').write('{}')\nPY`}), true)
check('sed -i en scripts sin reserva bloqueado', run('bash', {command: "sed -i 's/a/b/' scripts/x.sh"}), true)

// --- modo limited: comandos mutantes nuevos bloqueados ---
setMode('solo responde, no implementes')
check('limited: test bloqueado', run('bash', {command: `python3 factory.py test --work-id ${prefix}x --repo ${cwd}`}), true)
check('limited: publish bloqueado', run('bash', {command: `python3 factory.py publish --work-id ${prefix}x --repo ${cwd}`}), true)
check('limited: audit-data permitido (lectura)', run('bash', {command: `python3 factory.py audit-data --repo ${cwd}`}), false)

// --- gate de piloto (rollout_gate) ---
const work = join(cwd, '.software-factory', 'work', prefix + 'rollout')
mkdirSync(work, {recursive: true})
const verdict = join(cwd, 'pilot-verdict.json')
const contract = {version: 1, objective: 'x', tasks: [], rollout_gate: 'pilot-verdict.json'}
writeFileSync(join(work, 'contract.json'), JSON.stringify(contract))
check('sin archivo de veredicto bloquea', rolloutGateBlocked(cwd, prefix + 'rollout'), true)
writeFileSync(verdict, JSON.stringify({status: 'fail', reasons: ['p95 6.9s > 3s']}))
check('FAIL del piloto bloquea', rolloutGateBlocked(cwd, prefix + 'rollout'), true)
writeFileSync(verdict, JSON.stringify({status: 'pass', reasons: []}))
{ const fs = await import('node:fs'); const now = new Date(Date.now() - 1000); fs.utimesSync(verdict, now, now) }
check('PASS fresco permite', rolloutGateBlocked(cwd, prefix + 'rollout'), false)
// PASS vencido (>72 h): retrocedemos el mtime del archivo
const old = new Date(Date.now() - 80 * 3600 * 1000)
{ const fs = await import('node:fs'); fs.utimesSync(verdict, old, old) }
check('PASS vencido bloquea', rolloutGateBlocked(cwd, prefix + 'rollout'), true)
const future = new Date(Date.now() + 3600 * 1000)
{ const fs = await import('node:fs'); fs.utimesSync(verdict, future, future) }
check('PASS con fecha futura bloquea', rolloutGateBlocked(cwd, prefix + 'rollout'), true)
writeFileSync(join(work, 'contract.json'), JSON.stringify({...contract, rollout_gate: '../pilot-verdict.json'}))
check('ruta fuera del repositorio bloquea', rolloutGateBlocked(cwd, prefix + 'rollout'), true)
check('contrato sin rollout_gate no bloquea', rolloutGateBlocked(cwd, prefix + 'no-gate'), undefined)

console.log(`\nv9 guards: ${pass} pasan, ${fail} fallan`)
process.exit(fail ? 1 : 0)
