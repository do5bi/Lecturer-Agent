import assert from 'node:assert/strict'
import { spawn, execFileSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { once } from 'node:events'
import { resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { setTimeout as delay } from 'node:timers/promises'

const root = fileURLToPath(new URL('../../', import.meta.url))
const frontend = resolve(root, 'frontend')
const backend = resolve(root, 'backend')
const python = process.env.STUDENT_AGENT_TEST_PYTHON ?? resolve(
  backend, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python',
)
const modulePath = process.env.PLAYWRIGHT_MODULE ?? resolve(root, '.local/design-toolkit/node_modules/playwright/index.mjs')
const { chromium } = await import(pathToFileURL(resolve(modulePath)).href)
const api = 'http://127.0.0.1:8023'
const web = 'http://127.0.0.1:5193'
const route = '/student/courses/4e865cb6-3fbd-46c6-a3d1-31787a6de725/agent'
const liveDiagnostic = process.argv.includes('--diagnose-live')
const data = resolve(root, '.local')
await mkdir(data, { recursive: true })
const scratch = await mkdtemp(resolve(data, 'student-agent-test-'))
const env = {
  ...process.env,
  PYTHONPATH: backend,
  LECTURER_AGENT_AI_PROVIDER: liveDiagnostic ? 'ollama' : 'mock',
  LECTURER_AGENT_STUDENT_AGENT_DEMO: 'true',
  LECTURER_AGENT_SESSION_COOKIE_SECURE: 'false',
  LECTURER_AGENT_DATABASE_URL: 'sqlite:///' + resolve(scratch, 'database.sqlite3').replaceAll('\\', '/'),
  LECTURER_AGENT_MATERIAL_STORAGE_DIR: resolve(scratch, 'materials'),
  STUDENT_AGENT_DEMO_PASSWORD: randomBytes(24).toString('hex'),
}

async function ready(url, process) {
  for (let attempt = 0; attempt < 60 && process.exitCode === null; attempt++) {
    if ((await fetch(url, { signal: AbortSignal.timeout(1000) }).catch(() => null))?.ok) return
    await delay(150)
  }
  throw new Error('Missing isolated test service at ' + url)
}


async function compareLiveBrowser(page) {
  const cases = ["Hey, how are you?", "How many days in a year?", "What's your name?",
    "What is Python?", "Teach me the basics.", "Explain variables in Python with a simple code example."]
  const records = []
  const requestIds = new Set()
  const output = resolve(data, `student-ollama-browser-${randomBytes(5).toString('hex')}.json`)
  try {
    for (const question of cases) {
      const before = await page.getByRole('article').count()
      await page.getByLabel('Study question').fill(question)
      const incoming = page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname.endsWith('/messages'), { timeout: 330_000 })
      await page.getByRole('button', { name: 'Send', exact: true }).click()
      const response = await incoming
      const sent = response.request().postDataJSON()
      const record = { question, sent, status: response.status(), browser_matches_api: false }
      records.push(record)
      assert.equal(sent.message, question)
      assert.match(sent.request_id, /^[a-f0-9-]{36}$/i)
      assert.equal(requestIds.has(sent.request_id), false, 'A new UI send reused a request ID.')
      requestIds.add(sent.request_id)
      assert.equal(response.status(), 200)
      const turn = await response.json()
      record.turn_id = turn.id
      record.api_answer = turn.reply?.answer
      assert.equal(turn.question, question)
      assert.equal(turn.reply?.provenance, 'provider_output')
      await page.waitForFunction(count => document.querySelectorAll('.student-agent article').length === count, before + 1)
      const displayed = await page.getByRole('article').last().locator('p').nth(1).textContent()
      record.browser_matches_api = displayed === `Agent ${turn.reply.answer}`
      assert.equal(record.browser_matches_api, true, 'The rendered answer differs from the API response.')
    }
    console.log('Live browser requests and displayed replies matched the API.')
  } finally {
    await writeFile(output, JSON.stringify(records, null, 2), { flag: 'wx' })
    console.log(`Fictional browser diagnostic report: ${output}`)
  }
}

let server, vite, browser
try {
  execFileSync(python, ['-m', 'alembic', 'upgrade', 'head'], { cwd: backend, env, stdio: 'inherit' })
  execFileSync(python, ['tests/student_agent_demo.py'], { cwd: backend, env, stdio: 'inherit' })
  const config = resolve(scratch, 'vite.config.mjs')
  await writeFile(config, 'export default { preview: { proxy: { "/api": "' + api + '" } } }\n')
  server = spawn(python, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8023',
    '--no-access-log'], { cwd: backend, env, stdio: 'ignore' })
  vite = spawn(process.execPath, [resolve(frontend, 'node_modules/vite/bin/vite.js'), 'preview',
    '--host', '127.0.0.1', '--port', '5193', '--strictPort', '--config', config], { cwd: frontend, stdio: 'ignore' })
  await Promise.all([ready(api + '/api/v1/health', server), ready(web + route, vite)])

  browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH, headless: true })
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } })
  await page.goto(web + route)
  await page.getByLabel('Email').fill('student-agent@example.test')
  await page.getByLabel('Password').fill(env.STUDENT_AGENT_DEMO_PASSWORD)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.getByRole('button', { name: 'New conversation' }).click()
  if (liveDiagnostic) {
    await compareLiveBrowser(page)
  } else {
    await page.getByLabel('Study question').fill('Hello!')
    await page.getByRole('button', { name: 'Send', exact: true }).click()
    await page.getByText('General knowledge', { exact: true }).waitFor()
    await page.getByLabel('Study question').fill('How does routing use destination prefixes?')
    await page.getByRole('button', { name: 'Send', exact: true }).click()
    await page.getByText('Course sources', { exact: true }).waitFor()
    const citations = page.getByRole('list', { name: 'Course citations' })
    await citations.getByRole('button').first().click()
    await page.locator('blockquote').waitFor()
    await page.reload()
    await page.getByRole('button', { name: /Study session/ }).click()
    await page.getByText('Course sources', { exact: true }).waitFor()
    await page.getByRole('button', { name: 'Generate practice plan' }).click()
    await page.getByText(/foundational/).waitFor()
    await page.getByText('AI-assisted practice', { exact: true }).waitFor()
    await page.getByRole('button', { name: 'View memory and privacy settings' }).click()
    await page.getByText('prefix confusion · recurring · Demo', { exact: true }).waitFor()
    await page.getByRole('button', { name: /Remove observation/ }).first().click()
    await page.getByText('Observation removed.', { exact: true }).waitFor()
    assert.equal(await page.getByText('prefix confusion · recurring · Demo', { exact: true }).count(), 0)
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
    await page.getByRole('checkbox', { name: /Share practice observations/ }).check()
    await page.getByRole('button', { name: 'Save settings' }).click()
    await page.getByText('Settings saved.', { exact: true }).waitFor()
    await page.getByRole('button', { name: 'Sign out', exact: true }).click()
    await page.getByRole('heading', { name: 'Student sign-in' }).waitFor()
    console.log('Student Agent browser flow passed.')
  }
} finally {
  try {
    await browser?.close()
    await Promise.all([server, vite].map(async child => {
      if (!child?.pid || child.exitCode !== null || child.signalCode !== null) return
      const exited = once(child, 'exit')
      child.kill()
      await exited
    }))
  } finally {
    await rm(scratch, { recursive: true, force: true })
  }
}
