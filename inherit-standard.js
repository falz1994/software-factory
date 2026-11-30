import { existsSync, readFileSync, realpathSync, statSync, utimes, watch } from 'node:fs'
import { dirname, join, parse, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

function findPackageRoot(candidate) {
  if (typeof candidate !== 'string' || candidate.trim() === '') return undefined
  let current
  try {
    current = realpathSync(candidate)
  } catch {
    return undefined
  }
  const filesystemRoot = parse(current).root
  while (true) {
    const manifest = join(current, 'package.json')
    if (existsSync(manifest)) {
      try {
        if (JSON.parse(readFileSync(manifest, 'utf8')).name === '@deepseek-ai/dsh') return current
      } catch {
        // Keep walking: a neighboring invalid manifest is not the runtime.
      }
    }
    if (current === filesystemRoot) return undefined
    current = dirname(current)
  }
}

function findDshRuntimeRoot() {
  const candidates = [process.env.DSH_RUNTIME_ROOT, process.argv[1], process.env._]
  for (const directory of String(process.env.PATH || '').split(':')) {
    if (directory) candidates.push(join(directory, 'dsh'))
  }
  for (const candidate of candidates) {
    const root = findPackageRoot(candidate)
    if (root) return root
  }
  throw new Error('inherit-composition: no se pudo resolver el runtime activo de @deepseek-ai/dsh')
}

const runtimeRoot = findDshRuntimeRoot()
const runtimeModule = (packageName) => pathToFileURL(join(
  runtimeRoot,
  'node_modules',
  '@deepseek-ai',
  packageName,
  'lib',
  'index.js',
)).href

const [{ Group }, { entryListSchema, applyEntryPatches }, yaml] = await Promise.all([
  import(runtimeModule('cordis-plugin-loader')),
  import(runtimeModule('cordis-plugin-include')),
  import(pathToFileURL(join(runtimeRoot, 'node_modules', 'js-yaml', 'index.js')).href),
])

export const name = 'inherit-composition'
export const inject = ['loader']

function absolutizeLocalPlugins(rows, compositionFile) {
  const base = dirname(compositionFile)
  return rows.map((row) => {
    const copy = structuredClone(row)
    if (typeof copy.name === 'string' && /^\.\.?\//.test(copy.name)) {
      copy.name = pathToFileURL(resolve(base, copy.name)).href
    }
    if (copy.group === true && Array.isArray(copy.config)) {
      copy.config = absolutizeLocalPlugins(copy.config, compositionFile)
    }
    return copy
  })
}

function readComposition(compositionFile, patches) {
  const content = readFileSync(compositionFile, 'utf8')
  const parsed = yaml.load(content, { schema: entryListSchema })
  if (!Array.isArray(parsed)) {
    throw new TypeError(`inherit-composition: ${compositionFile} must contain a top-level row list`)
  }
  const patched = applyEntryPatches(parsed, patches, (message, ...args) => {
    console.warn(`inherit-composition: ${message}`, ...args)
  })
  return absolutizeLocalPlugins(patched, compositionFile)
}

export async function apply(ctx, config = {}) {
  const defaultPath = join(runtimeRoot, 'node_modules', '@deepseek-ai', 'dsh-agent-presets', 'presets', 'standard', 'agent.cordis.yml')
  const compositionFile = config.path ? fileURLToPath(new URL(config.path, ctx.baseUrl)) : defaultPath
  const wrapperFile = fileURLToPath(new URL('agent.cordis.yml', ctx.baseUrl))
  const rows = readComposition(compositionFile, config.patches)

  // Bare @deepseek-ai/* rows resolve from the active Harness package; local
  // rows were converted to file URLs relative to the inherited composition.
  const inheritedContext = ctx.extend({
    baseUrl: pathToFileURL(`${runtimeRoot}/`).href,
  })
  const handle = inheritedContext.plugin(Group, rows)
  await handle

  // Preserve Harness' generation contract: do not mutate an active session.
  // Touch only the tiny wrapper when the parent changes, so the next session
  // receives a new standing generation while existing sessions keep theirs.
  let debounce
  const watcher = watch(compositionFile, { persistent: false }, () => {
    clearTimeout(debounce)
    debounce = setTimeout(() => {
      try {
        const stamp = statSync(wrapperFile)
        utimes(wrapperFile, stamp.atime, new Date(), () => {})
      } catch (error) {
        ctx.logger?.warn?.(`inherit-composition: no pude marcar ${wrapperFile}: ${error instanceof Error ? error.message : String(error)}`)
      }
    }, 100)
  })
  watcher.on('error', (error) => {
    ctx.logger?.warn?.(`inherit-composition: watcher falló para ${compositionFile}: ${error.message}`)
  })

  return () => {
    clearTimeout(debounce)
    watcher.close()
  }
}

