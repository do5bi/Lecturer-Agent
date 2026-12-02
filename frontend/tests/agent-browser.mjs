import assert from 'node:assert/strict'
import { spawn, execFileSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { createServer } from 'node:http'
import { once } from 'node:events'
import { createInterface } from 'node:readline'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { verifyAudit, verifyAuditTabs } from './final-audit-browser.mjs'
import { verifyRecommendations } from './recommendation-browser.mjs'
import { captureBefore, verifyNotifications } from './notifications-browser.mjs'

const root = fileURLToPath(new URL('../../', import.meta.url))
const backend = resolve(root, 'backend')
const frontend = resolve(root, 'frontend')
const python = resolve(backend, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python')
const mcpEntry = resolve(root, process.env.PLAYWRIGHT_MCP_CLI || '.local/design-toolkit/node_modules/@playwright/mcp/cli.js')
const output = resolve(root, process.env.LECTURER_AGENT_BROWSER_OUTPUT ?? '.local/agent-browser')
const api = 'http://127.0.0.1:8012'
const web = 'http://127.0.0.1:5182'
const modelFixture = process.argv.includes('--ollama-fixture')
const recommendationSuite = process.argv.includes('--recommendations')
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
let apiProcess, frontendProcess, mcp, fixtureServer, fixturePort
try {
  if (modelFixture) {
    fixtureServer = createServer(async (incoming, response) => {
      response.setHeader('Content-Type', 'application/json')
      if (incoming.url === '/api/tags') {
        response.end(JSON.stringify({ models: [{ name: 'qwen3:4b', size: 2497293931 }] }))
      } else if (incoming.url === '/api/chat') {
        const chunks = []
        for await (const part of incoming) chunks.push(part)
        const requested = JSON.parse(Buffer.concat(chunks).toString('utf8'))
        const context = JSON.parse(requested.messages[1].content)
        const arabic = /[\u0621-\u064a]/.test(context.question)
        const citation = (context.question.startsWith('What concrete classroom activity')
          ? context.sources.find(source => source.kind !== 'policy') : null) ?? context.sources.find(source => source.kind === 'document')
          ?? context.sources.find(source => source.kind === 'topic') ?? context.sources[0]
        if (context.question === 'What weekly topics cover routing?') await delay(900)
        if (context.question.includes('Cancel this fictional question')) await delay(2500)
        const answer = arabic
          ? 'عنوان الشبكة هو 192.168.1.0 وعنوان البث هو 192.168.1.255.'
          : context.question === 'What weekly topics cover routing?'
            ? ['## Routing in Week 6', '', '- Compare routing tables', '- Trace a packet',
              '', '| Concept | Example |', '| --- | --- |', '| Prefix | Match the destination |',
              '', 'Inspect ' + String.fromCharCode(96) + 'show ip route' + String.fromCharCode(96) + '.',
              '', String.fromCharCode(96).repeat(3), 'destination -> next hop', String.fromCharCode(96).repeat(3),
              '', '<b data-fixture-html>Ignored markup</b>', '', '[Untrusted destination](/sample-link)',
              '', '![Local image alternative](/sample-image)'].join('\n')
            : 'Use the course record to plan the next discussion.'
        response.end(JSON.stringify({ done: true, done_reason: 'stop', message: { role: 'assistant', thinking: 'A hidden fixture marker.',
          content: JSON.stringify({ answer, citation_ids: citation ? [citation.id] : [], insufficient_evidence: !citation, limitations: [] }),
        } }))
      } else {
        response.statusCode = 404
        response.end('{}')
      }
    })
    fixtureServer.listen(0, '127.0.0.1')
    await once(fixtureServer, 'listening')
    fixturePort = fixtureServer.address().port
    Object.assign(settings, { LECTURER_AGENT_AI_PROVIDER: 'ollama', LECTURER_AGENT_OLLAMA_MODEL: 'qwen3:4b',
      LECTURER_AGENT_OLLAMA_BASE_URL: 'http://127.0.0.1:' + fixturePort })
  }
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
    method: 'POST', headers: { Connection: 'close', 'X-Lecturer-Request': '1', 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: fixtureEmail, password: settings.LECTURER_AGENT_DEV_PASSWORD }),
  })
  assert.equal(session.status, 200)
  const { csrf_token, user } = await session.json()
  const [cookie] = session.headers.getSetCookie()[0].split(';')
  const split = cookie.indexOf('=')
  const headers = { Connection: 'close', Cookie: cookie, 'X-CSRF-Token': csrf_token }
  const courses = await fetch(api + '/api/v1/courses', { headers })
  assert.equal(courses.status, 200)
  const course = (await courses.json()).find(item => item.code === 'NET302')
  assert.ok(course)
  const storage = { cookies: [{ name: cookie.slice(0, split), value: cookie.slice(split + 1),
    domain: '127.0.0.1', path: '/', expires: -1, httpOnly: true, secure: false, sameSite: 'Lax' }],
    origins: [{ origin: web, localStorage: [{ name: 'lecturer-agent-course-' + user.id, value: course.id }] }] }
  await writeFile(state, JSON.stringify(storage), { flag: 'wx' })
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
    if (result.isError) throw new Error(result.content.map(item => input?.password ? item.text.replaceAll(input.password, '[redacted]') : item.text).join('\n'))
    return result
  }

  if (process.argv.includes('--final-audit')) {
    await verifyAudit({ web, run, mcp, password: settings.LECTURER_AGENT_DEV_PASSWORD, course, alternate })
  } else if (process.argv.includes('--audit-tabs')) {
    await verifyAuditTabs({ web, run, course })
  } else if (process.argv.includes('--notifications-before')) {
    await captureBefore({ web, run, mcp })
  } else if (process.argv.includes('--notifications')) {
    await verifyNotifications({ api, web, course, alternate, headers, password: settings.LECTURER_AGENT_DEV_PASSWORD, run, mcp })
  } else if (recommendationSuite) {
    await verifyRecommendations({ api, web, course, alternate, headers, run, mcp, fixtureServer, fixturePort })
  } else {
  await run(async (page, input) => {
    await page.goto(input.web + '/lecturer')
    const nav = page.locator('.sidebar').getByRole('link', { name: 'Lecturer Agent', exact: true })
    await nav.click()
    await page.getByRole('heading', { name: 'Central Lecturer Agent', exact: true }).waitFor()
    page.__warnings = []
    page.on('pageerror', error => page.__warnings.push(error.message))
    page.on('console', msg => { if (['warning', 'error'].includes(msg.type())) page.__warnings.push(msg.text()) })
    if (input.modelFixture) await page.getByText(/Ready for local inference/).waitFor()
    const courses = page.getByLabel('Course', { exact: true })
    await courses.selectOption(input.alternate)
    await page.getByText('No saved conversations for this course.', { exact: true }).waitFor()
    if (!page.url().includes(input.alternate)) throw Error('Wrong alternate course context')
    await courses.selectOption(input.course)
    if (!page.url().includes(input.course)) throw Error('Wrong primary course context')
    await page.locator('.sidebar').getByRole('link', { name: 'Overview', exact: true }).click()
    await page.getByRole('link', { name: 'Open Lecturer Agent', exact: true }).click()
    if (!page.url().includes(input.course)) throw Error('Dashboard did not open the selected course')
    await page.getByRole('button', { name: 'What are the learning objectives of this course?' }).click()
    const composer = page.getByLabel('Ask about this course')
    await composer.waitFor()
    if (await composer.inputValue() !== 'What are the learning objectives of this course?') throw Error('Welcome suggestion did not fill the composer')
    const send = async question => {
      await page.getByLabel('Ask about this course').fill(question)
      await page.getByRole('button', { name: 'Send question', exact: true }).click()
      if (input.modelFixture && question === 'What weekly topics cover routing?') await page.getByText(/generating locally/).waitFor()
      await page.locator('.agent-turn').last().getByText(question, { exact: true }).waitFor()
    }
    await send('What weekly topics cover routing?')
    await page.getByRole('heading', { name: 'What weekly topics cover routing', exact: true }).waitFor()
    const automaticTitle = page.getByRole('link', { name: 'What weekly topics cover routing', exact: true })
    await automaticTitle.waitFor()
    if (await automaticTitle.getAttribute('aria-current') !== 'page') throw Error('Selected conversation was not highlighted')
    if (input.modelFixture) {
      const first = page.locator('.agent-turn').first()
      await first.getByRole('heading', { name: 'Routing in Week 6' }).waitFor()
      await first.getByRole('table').waitFor()
      await first.locator('pre code').getByText('destination -> next hop').waitFor()
      await first.locator('p code').getByText('show ip route').waitFor()
      await first.getByText('Trace a packet', { exact: true }).waitFor()
      if (await first.locator('[data-fixture-html], .agent-response img, .agent-response a').count()) throw Error('Non-source markup was rendered')
      await first.getByText('Untrusted destination', { exact: true }).waitFor()
      await first.getByRole('button', { name: 'Copy answer' }).click()
      await first.getByText('Answer copied.', { exact: true }).waitFor()
      await first.locator('summary').filter({ hasText: 'Cited sources' }).click()
      await first.locator('summary').filter({ hasText: 'Additional evidence' }).waitFor()
    }
    const topic = page.locator('.agent-turn').last().getByRole('link', { name: /Week 6 · Routing/ })
    await topic.waitFor()
    await page.getByRole('heading', { name: input.modelFixture ? 'AI-generated response' : 'Evidence lookup', exact: true }).waitFor()
    if (input.modelFixture) await page.locator('.agent-turn').last().getByText('Weekly topic', { exact: true }).first().waitFor()
    const conversation = page.url()
    await topic.click()
    await page.getByRole('heading', { name: 'Weekly topics', exact: true }).waitFor()
    await page.goto(conversation)
    await page.locator('.agent-turn').first().getByText('What weekly topics cover routing?', { exact: true }).waitFor()
    await page.getByRole('button', { name: 'Rename', exact: true }).click()
    await page.getByLabel('Conversation title').fill('Fictional release notes')
    await page.getByRole('button', { name: 'Save title', exact: true }).click()
    await page.getByRole('heading', { name: 'Fictional release notes', exact: true }).waitFor()

    const search = page.getByLabel('Search conversations')
    await search.fill('no matching title')
    await page.getByText('No conversations match your search.').waitFor()
    await search.fill('release notes')
    await page.getByRole('link', { name: 'Fictional release notes', exact: true }).waitFor()
    await search.clear()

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
    if (input.modelFixture) await latest.locator('summary').filter({ hasText: 'Cited sources' }).click()
    await latest.getByText('Document text · Paragraph 1', { exact: true }).waitFor()
    const source = latest.getByRole('link', { name: input.fixtureTitle, exact: true })
    const actual = await source.getAttribute('href')
    if (actual !== input.filePath) throw Error('Reference does not point to the authorized material route')
    const response = await page.request.get(new URL(actual, input.web).href)
    if (!response.ok() || !response.headers()['content-disposition']?.startsWith('attachment;')) throw Error('Authorized download failed')
    await page.reload()
    await page.getByRole('heading', { name: 'Fictional release notes', exact: true }).waitFor()
    if (input.modelFixture) await page.locator('.agent-turn').nth(2).locator('summary').filter({ hasText: 'Cited sources' }).click()
    await page.locator('.agent-turn').nth(2).getByRole('link', { name: input.fixtureTitle, exact: true }).waitFor()
    if (input.modelFixture) {
      const before = await page.locator('.agent-turn').count()
      const text = page.getByLabel('Ask about this course')
      await text.fill('Cancel this fictional question')
      await text.press('Shift+Enter')
      await text.press('End')
      await text.press('Enter')
      await page.getByRole('button', { name: 'Cancel request' }).click()
      await page.getByText('Request cancelled.', { exact: true }).waitFor()
      if (await text.inputValue() !== 'Cancel this fictional question\n') throw Error('Cancelled draft or multiline input was lost')
      if (await page.locator('.agent-turn').count() !== before) throw Error('A cancelled response appeared')
      const url = new URL(page.url())
      const history = await page.request.get(input.web + '/api/v1/lecturer-agent/courses/' + input.course +
        '/conversations/' + url.searchParams.get('conversation'))
      if ((await history.json()).turns.length !== before) throw Error('A cancelled request was persisted')
      await send('اشرح لي الفرق بين Network Address و Broadcast Address باستخدام مثال 192.168.1.0/24.')
      const answer = page.locator('.agent-turn').last().locator('.agent-response')
      if (await answer.evaluate(node => getComputedStyle(node).direction) !== 'rtl') throw Error('Arabic answer did not render right-to-left')
      if (!(await answer.textContent()).includes('192.168.1.255')) throw Error('Mixed-script technical text was lost')
      const english = page.locator('.agent-turn').first().locator('.agent-response')
      if (await english.evaluate(node => getComputedStyle(node).direction) !== 'ltr') throw Error('English answer did not render left-to-right')
      if (await page.getByText('A hidden fixture marker.', { exact: true }).count()) throw Error('Hidden reasoning was shown')
    }
  }, { web, course: course.id, alternate: alternate.id, fixtureTitle, filePath, modelFixture })
  console.log('PASS navigation, automatic naming, search, rename, material opt-in and authorized evidence')

  for (const [width, height] of [[1920, 1080], [1440, 900], [834, 1112], [390, 844]]) {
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
        const historyToggle = page.getByRole('button', { name: 'Conversations', exact: true })
        if (await historyToggle.isVisible() !== (viewport.width <= 720)) throw Error('Conversation toggle has the wrong breakpoint')
        if (viewport.width <= 720) await historyToggle.click()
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
      if (modelFixture && (width === 1440 || width === 390)) {
        await run(async page => {
          await page.locator('.agent-transcript').evaluate(element => { element.scrollTop = 0 })
          await page.locator('.workspace-scroll').evaluate(element => { element.scrollTop = 0 })
          await page.locator('.agent-compose textarea').blur()
          const sendButton = page.getByRole('button', { name: 'Send question', exact: true })
          const rect = await sendButton.boundingBox()
          if (!rect || rect.y + rect.height > (await page.evaluate(() => innerHeight))) throw Error('Composer actions are below the viewport')
        })
        const shot = await mcp.send('tools/call', { name: 'browser_take_screenshot',
          arguments: { filename: (process.env.LECTURER_AGENT_BROWSER_OUTPUT ?? '.local/agent-browser') + '/ollama-fixture-' + width + '-' + theme + '.png', scale: 'css' } })
        if (shot.isError) throw Error('Could not capture browser verification screenshot')
      }
      console.log('PASS ' + width + ' × ' + height + ' ' + theme)
    }
  }

  if (modelFixture) {
    const closed = once(fixtureServer, 'close')
    fixtureServer.close()
    fixtureServer.closeAllConnections()
    await closed
    await run(async page => {
      await page.getByRole('button', { name: 'Check connection' }).click()
      await page.getByText(/Ollama is offline/).first().waitFor()
      await page.getByLabel('Ask about this course').fill('Could you help with the routing topics?')
      await page.getByRole('button', { name: 'Send question' }).click()
      await page.getByRole('heading', { name: 'Model unavailable', exact: true }).waitFor()
    })
    fixtureServer.listen(fixturePort, '127.0.0.1')
    await once(fixtureServer, 'listening')
    await run(async page => {
      await page.getByRole('button', { name: 'Check connection' }).click()
      await page.getByText(/Ready for local inference/).waitFor()
      const count = await page.locator('.agent-turn').count()
      await page.getByRole('button', { name: 'Retry question', exact: true }).click()
      await page.locator('.agent-turn').last().getByRole('heading', { name: 'AI-generated response' }).waitFor()
      if (await page.locator('.agent-turn').count() !== count) throw Error('Retry created a duplicate message')
      if (page.__warnings.length) throw Error(page.__warnings.join('\n'))
    })
    console.log('PASS fixture Markdown and copy, multiline input and cancellation, bilingual output, offline and in-place retry')
  }

  await run(async page => {
    await page.setViewportSize({ width: 1440, height: 900 })
    const activeConversation = page.url()
    for (const [label, href, heading] of [
      ['My Courses', '/lecturer/courses', 'My courses'],
      ['Learning Materials', '/lecturer/materials', 'Learning materials'],
      ['Students', '/lecturer/students', 'Students'],
      ['Learning Missions', '/lecturer/missions', 'Learning missions'],
      ['Academic Policies', '/lecturer/policies', 'Academic policies'],
    ]) {
      const route = page.locator('.sidebar').getByRole('link', { name: label, exact: true })
      if (new URL(await route.getAttribute('href'), page.url()).pathname !== href) throw Error('Missing lecturer destination: ' + label)
      await route.click()
      await page.getByRole('heading', { name: heading, exact: true }).waitFor()
    }
    await page.goto(activeConversation)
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
  console.log('PASS existing lecturer navigation and persistent conversation deletion')
  }
} finally {
  mcp?.lines.close()
  if (fixtureServer?.listening) fixtureServer.close()
  await Promise.all([stop(mcp?.control), stop(frontendProcess), stop(apiProcess)])
  if (dirname(scratch) !== output) throw new Error('Unexpected temporary test directory')
  await rm(scratch, { recursive: true, force: true, maxRetries: 8, retryDelay: 200 })
}
