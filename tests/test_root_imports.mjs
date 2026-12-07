/**
 * v30: lección del montaje roto — node --check deja pasar un template literal
 * cerrado antes de tiempo porque `identificador`...` parsea como tagged template.
 * La única verificación honesta de los archivos del root es IMPORTARLOS de verdad:
 * el montaje real de una sesión hace exactamente eso y falla con el texto literal.
 */
import fs from 'node:fs'
const { readdirSync, readFileSync } = fs
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const runtimeRoot=process.env.DSH_RUNTIME_ROOT
if(!runtimeRoot){console.log('SKIP: define DSH_RUNTIME_ROOT para apuntar al runtime activo de DSH');process.exit(0)}
const root=join(runtimeRoot,'node_modules')
const yaml=await import(root+'/js-yaml/index.js')
const parse=p=>yaml.load(fs.readFileSync(p,'utf8'))

const ROOT = dirname(fileURLToPath(import.meta.url)) + '/..'
const composition = parse(join(ROOT, 'agent.cordis.yml'))

let fallos = 0
const fail = mensaje => { console.error('FALLA:', mensaje); fallos += 1 }

if (!Array.isArray(composition)) fail('el composition no es una lista de filas')
const refs = (JSON.stringify(composition).match(/\.\/[A-Za-z0-9_.-]+\.(?:js|py)/g) ?? [])
if (refs.length === 0) fail('la composición no referencia archivos ./')
const files = readdirSync(ROOT)
for (const ref of refs) if (!files.includes(ref.slice(2))) fail(`la referencia ${ref} no existe en el root`)

for (const file of readdirSync(ROOT).filter(f => f.endsWith('.js'))) {
  try {
    const mod = await import(join(ROOT, file))
    if (!mod) fail(`${file} importa pero no exporta nada`)
  } catch (error) {
    fail(`${file} NO importa: ${String(error.message).slice(0, 120)}`)
  }
}

if (fallos) { console.error(`Root imports: ${fallos} fallo(s)`); process.exit(1) }
console.log('PASS: cada archivo del root importa de verdad (montaje de sesión sin sorpresas)')
