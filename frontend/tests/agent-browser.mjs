import assert from 'node:assert/strict'
import { spawn, execFileSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../../', import.meta.url))
const backend = resolve(root, 'backend')
const frontend = resolve(root, 'frontend')
const python = resolve(backend, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python')
const mcpEntry = resolve(root, process.env.PLAYWRIGHT_MCP_CLI || '.local/design-toolkit/node_modules/@playwright/mcp/cli.js')
const output = resolve(root, '.local/agent-browser')
const api = 'http://127.0.0.1:8012'
const web = 'http://127.0.0.1:5182'
const fixtureEmail = 'lecturer@example.test'
const fixtureTitle = 'Fictional kestrel routing handout'

function launch(file, args, options) {
  return spawn(file, args, { windowsHide: true, stdio: 'ignore', ...options })
}

function startMcp(state) {
  const control = launch(process.execPath, [
    mcpEntry, '--browser', process.env.PLAYWRIGHT_BROWSER || 'msedge', '--headless', '--isolated',
    '--caps', 'testing', '--allowed-origins', web, '--storage-state', state, '--output-dir', output,
  ], { cwd: root, stdio: ['pipe', 'pipe', 'inherit'] })
  const pending = new Map()
  let next = 0
  const lines = createInterface({ input: control.stdout })
  lines.on('line', line => {
    const response = JSON.parse(line)
    const callback = pending.get(response.id)
    if (callback) callback(response)
  })
  control.on('error', () => {
    for (const callback of pending.values()) callback({ error: { message: 'Playwright MCP failed to start.' } })
  })
  control.on('exit', () => {
    for (const callback of pending.values()) callback({ error: { message: 'Playwright MCP exited unexpectedly.' } })
  })
  function send(method, params, notification = false) {
    const id = notification ? undefined : ++next
    const request = JSON.stringify({ jsonrpc: '2.0', method, id, params }) + '\n'
    if (notification) return control.stdin.write(request)
    return new Promise((approve, reject) => {
      const timer = setTimeout(() => {
        pending.delete(id)
        reject(new Error('Playwright MCP timed out: ' + method))
      }, 45_000)
      pending.set(id, response => {
        clearTimeout(timer)
        pending.delete(id)
        if (response.error) reject(new Error(response.error.message))
        else approve(response.result)
      })
      control.stdin.write(request)
    })
  }
  return { send, control, lines }
}

async function available(url, child) {
  for (let attempt = 0; attempt < 50 && child.exitCode === null; attempt++) {
    if ((await fetch(url, { signal: AbortSignal.timeout(1500) }).catch(() => null))?.ok) return
    await delay(150)
  }
  throw new Error('Isolated test service did not start: ' + url)
}

async function stop(child) {
  if (!child?.pid || child.exitCode !== null || child.signalCode !== null) return
  const done = new Promise(ok => child.once('exit', ok))
  child.kill()
  await done
}

await mkdir(output, { recursive: true })
const scratch = await mkdtemp(resolve(output, 'test-'))
const state = resolve(scratch, 'state.json')
const settings = {
  ...process.env,
  LECTURER_AGENT_AI_PROVIDER: 'disabled',
  LECTURER_AGENT_SESSION_COOKIE_SECURE: 'false',
  LECTURER_AGENT_DATABASE_URL: 'sqlite:///' + resolve(scratch, 'db.sqlite3').replaceAll('\\', '/'),
  LECTURER_AGENT_MATERIAL_STORAGE_DIR: resolve(scratch, 'materials'),
  LECTURER_AGENT_DEV_PASSWORD: randomBytes(24).toString('hex'),
}
let apiProcess, frontendProcess, mcp
try {
  for (const args of [['alembic', 'upgrade', 'head'], ['app.seed_development']]) {
    execFileSync(python, ['-m', ...args], { cwd: backend, env: settings, windowsHide: true })
  }
  apiProcess = launch(python, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8012', '--loop', 'asyncio', '--http', 'h11'],
    { cwd: backend, env: settings })
  const config = resolve(scratch, 'vite.config.mjs')
  await writeFile(config, 'export default { preview: { proxy: { "/api": "' + api + '" } } }\n')
  frontendProcess = launch(process.execPath, [resolve(frontend, 'node_modules/vite/bin/vite.js'), 'preview',
    '--host', '127.0.0.1', '--port', '5182', '--strictPort', '--config', config], { cwd: frontend })
  await Promise.all([available(api + '/api/v1/health', apiProcess), available(web + '/lecturer', frontendProcess)])

  const session = await fetch(api + '/api/v1/auth/login', {
    method: 'POST', headers: { 'X-Lecturer-Request': '1', 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: fixtureEmail, password: settings.LECTURER_AGENT_DEV_PASSWORD }),
  })
  assert.equal(session.status, 200)
  const { csrf_token } = await session.json()
  const [cookie] = session.headers.getSetCookie()[0].split(';')
  const split = cookie.indexOf('=')
  await writeFile(state, JSON.stringify({ cookies: [{ name: cookie.slice(0, split), value: cookie.slice(split + 1),
    domain: '127.0.0.1', path: '/', expires: -1, httpOnly: true, secure: false, sameSite: 'Lax' }], origins: [] }), { flag: 'wx' })
  const headers = { Cookie: cookie, 'X-CSRF-Token': csrf_token }
  const courses = await fetch(api + '/api/v1/courses', { headers })
  assert.equal(courses.status, 200)
  const course = (await courses.json()).find(item => item.code === 'NET302')
  assert.ok(course)
  const second = await fetch(api + '/api/v1/courses', {
    method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' },
    body: JSON.stringify({ name: 'Fictional applied networks', code: 'NET471', semester: 'Semester 1', academic_year: '2026/2027' }),
  })
  assert.equal(second.status, 201)
  const alternate = await second.json()

  const documentBytes = execFileSync(python, ['-c',
    'from test_lecturer_agent import docx; import sys; sys.stdout.buffer.write(docx("Kestrel routing compares two fictional packet paths."))',
  ], { cwd: resolve(backend, 'tests'), env: { ...settings, PYTHONPATH: backend }, windowsHide: true })
  const form = new FormData()
  form.set('course_id', course.id)
  form.set('title', fixtureTitle)
  form.set('file', new Blob([documentBytes]), 'routing.docx')
  const uploaded = await fetch(api + '/api/v1/materials', { method: 'POST', headers, body: form })
  assert.equal(uploaded.status, 201)
  const material = await uploaded.json()
  const filePath = '/api/v1/materials/' + material.id + '/file'
  assert.equal((await fetch(api + filePath)).status, 401, 'The file requires authentication')

  mcp = startMcp(state)
  await mcp.send('initialize', { protocolVersion: '2024-11-05', capabilities: {}, clientInfo: { name: 'lecturer-agent-smoke', version: '1' } })
  mcp.send('notifications/initialized', {}, true)

  async function run(scenario, input) {
    const result = await mcp.send('tools/call', { name: 'browser_run_code_unsafe',
      arguments: { code: 'async page => (' + scenario.toString() + ')(page,' + JSON.stringify(input ?? null) + ')' } })
    if (result.isError) throw new Error(result.content.map(item => item.text).join('\n'))
  }

  await run(async (page, input) => {
    await page.goto(input.web + '/lecturer')
    const nav = page.locator('.sidebar').getByRole('link', { name: 'Lecturer Agent', exact: true })
    await nav.click()
    await page.getByRole('heading', { name: 'Central Lecturer Agent', exact: true }).waitFor()
    const courses = page.getByLabel('Course', { exact: true })
    await courses.selectOption(input.alternate)
    await page.getByText('No saved conversations for this course.', { exact: true }).waitFor()
    if (!page.url().includes(input.alternate)) throw Error('Wrong alternate course context')
    await courses.selectOption(input.course)
    if (!page.url().includes(input.course)) throw Error('Wrong primary course context')
    await page.locator('.sidebar').getByRole('link', { name: 'Overview', exact: true }).click()
    await page.getByRole('link', { name: 'Open Lecturer Agent', exact: true }).click()
    if (!page.url().includes(input.course)) throw Error('Dashboard did not open the selected course')
    await page.getByRole('button', { name: 'New conversation', exact: true }).click()
    const send = async question => {
      await page.getByLabel('Ask about this course').fill(question)
      await page.getByRole('button', { name: 'Send question', exact: true }).click()
      await page.locator('.agent-turn').last().getByText(question, { exact: true }).waitFor()
    }
    await send('What weekly topics cover routing?')
    const topic = page.locator('.agent-turn').last().getByRole('link', { name: /Week 6 · Routing/ })
    await topic.waitFor()
    await page.getByRole('heading', { name: 'Evidence lookup', exact: true }).waitFor()
    const conversation = page.url()
    await topic.click()
    await page.getByRole('heading', { name: 'Weekly topics', exact: true }).waitFor()
    await page.goto(conversation)
    await page.locator('.agent-turn').first().getByText('What weekly topics cover routing?', { exact: true }).waitFor()
    await page.getByRole('button', { name: 'Rename', exact: true }).click()
    await page.getByLabel('Conversation title').fill('Fictional release notes')
    await page.getByRole('button', { name: 'Save title', exact: true }).click()
    await page.getByRole('heading', { name: 'Fictional release notes', exact: true }).waitFor()

    const include = page.getByRole('checkbox', { name: 'Search uploaded materials' })
    if (await include.isChecked()) throw Error('Material lookup must be opt-in')
    await send('Find Kestrel routing')
    const prior = page.locator('.agent-turn').last()
    if (await prior.getByRole('link', { name: input.fixtureTitle, exact: true }).count()) throw Error('Material appeared without consent')
    await prior.getByText('What’s unavailable', { exact: true }).click()
    await prior.getByText('Uploaded materials were excluded from this question.', { exact: true }).waitFor()
    await include.check()
    await send('Show the Kestrel routing handout')
    const latest = page.locator('.agent-turn').last()
    await latest.getByText('Document text · Paragraph 1', { exact: true }).waitFor()
    const source = latest.getByRole('link', { name: input.fixtureTitle, exact: true })
    const actual = await source.getAttribute('href')
    if (actual !== input.filePath) throw Error('Reference does not point to the authorized material route')
    const response = await page.request.get(new URL(actual, input.web).href)
    if (!response.ok() || !response.headers()['content-disposition']?.startsWith('attachment;')) throw Error('Authorized download failed')
    await page.reload()
    await page.getByRole('heading', { name: 'Fictional release notes', exact: true }).waitFor()
    await page.locator('.agent-turn').nth(2).getByRole('link', { name: input.fixtureTitle, exact: true }).waitFor()
  }, { web, course: course.id, alternate: alternate.id, fixtureTitle, filePath })
  console.log('PASS navigation, course context, conversation history and rename, material opt-in and authorized evidence')

  for (const [width, height] of [[1440, 900], [834, 1112], [390, 844]]) {
    for (const theme of ['light', 'dark']) {
      await run(async (page, viewport) => {
        await page.setViewportSize({ width: viewport.width, height: viewport.height })
        await page.emulateMedia({ colorScheme: viewport.theme, reducedMotion: 'reduce' })
        await page.waitForFunction(theme => document.documentElement.dataset.theme === theme, viewport.theme)
        async function reachable(control, label) {
          await control.scrollIntoViewIfNeeded()
          const exposed = await control.evaluate(node => {
            const box = node.getBoundingClientRect()
            const hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2)
            return box.width > 0 && box.height > 0 && (node === hit || node.contains(hit))
          })
          if (!exposed) throw Error(label + ' is obscured')
        }
        const history = page.getByRole('link', { name: 'Fictional release notes', exact: true })
        await reachable(history, 'Conversation history link')
        await history.click()
        const text = page.getByLabel('Ask about this course')
        await reachable(text, 'Message composer')
        await text.fill('Responsive smoke check')
        await reachable(page.getByRole('button', { name: 'Send question', exact: true }), 'Send button')
        await text.clear()
        const overflow = await page.evaluate(() => {
          const pane = document.querySelector('.workspace-scroll')
          return document.documentElement.scrollWidth > innerWidth || pane.scrollWidth > pane.clientWidth
        })
        if (overflow) throw Error('Horizontal overflow in Agent workspace')
      }, { width, height, theme })
      console.log('PASS ' + width + ' × ' + height + ' ' + theme)
    }
  }

  await run(async page => {
    await page.getByRole('button', { name: 'Delete', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: 'Delete this conversation?' })
    await dialog.getByRole('button', { name: 'Cancel', exact: true }).click()
    await page.getByRole('heading', { name: 'Fictional release notes', exact: true }).waitFor()
    await page.getByRole('button', { name: 'Delete', exact: true }).click()
    await dialog.getByRole('button', { name: 'Delete conversation', exact: true }).click()
    await page.getByText('No saved conversations for this course.', { exact: true }).waitFor()
    await page.reload()
    await page.getByText('No saved conversations for this course.', { exact: true }).waitFor()
  })
  console.log('PASS confirmation and persistent conversation deletion')
} finally {
  mcp?.lines.close()
  await Promise.all([stop(mcp?.control), stop(frontendProcess), stop(apiProcess)])
  if (dirname(scratch) !== output) throw new Error('Unexpected temporary test directory')
  await rm(scratch, { recursive: true, force: true, maxRetries: 8, retryDelay: 200 })
}
