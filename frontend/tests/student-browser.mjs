import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { spawn, execFileSync } from 'node:child_process'
import { mkdir, readFile } from 'node:fs/promises'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { join, resolve } from 'node:path'
import { createServer } from '../node_modules/vite/dist/node/index.js'

const root = fileURLToPath(new URL('../../', import.meta.url))
const run = join(root, '.local', 'student-browser', randomUUID())
const backend = join(root, 'backend')
const python = process.env.STUDENT_TEST_PYTHON ?? join(backend, '.venv', 'Scripts', 'python.exe')
const playwright = process.env.PLAYWRIGHT_MODULE ?? join(root, '.local/browser-tools/node_modules/playwright-core/index.mjs')
const chrome = process.env.PLAYWRIGHT_CHROMIUM_PATH ?? 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const api = 'http://127.0.0.1:8026'
const ui = 'http://127.0.0.1:5196'
const courseId = 'e754415e-a437-4a88-bb25-11b7347643f5'
const password = randomUUID()
const env = {
  ...process.env,
  LECTURER_AGENT_DATABASE_URL: 'sqlite:///' + join(run, 'student.sqlite3').replaceAll('\\', '/'),
  LECTURER_AGENT_MATERIAL_STORAGE_DIR: join(run, 'materials'),
  LECTURER_AGENT_AI_PROVIDER: 'mock',
  LECTURER_AGENT_DEV_PASSWORD: password,
  LECTURER_AGENT_STUDENT_DEMO_PASSWORD: password,
  PYTHONPYCACHEPREFIX: join(run, 'pycache'),
}
const login = { 'X-Lecturer-Request': '1' }
const report = []
const course = '/student/courses/' + courseId

async function ready(url) {
  for (let tries = 0; tries < 60; tries++) {
    try { if ((await fetch(url)).ok) return } catch {}
    await new Promise(wake => setTimeout(wake, 250))
  }
  throw new Error('Server did not start at ' + url)
}

await mkdir(run, { recursive: true })
const pdf = join(run, 'subnetting.pdf')
execFileSync(python, ['-m', 'alembic', 'upgrade', 'head'], { cwd: backend, env, stdio: 'inherit' })
execFileSync(python, ['-m', 'app.modules.student.demo'], { cwd: backend, env, stdio: 'inherit' })
execFileSync(python, ['-c', 'import sys; from pypdf import PdfWriter; p = PdfWriter(); p.add_blank_page(220, 220); p.write(sys.argv[1])', pdf], { cwd: backend, env })
const server = spawn(python, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8026', '--no-access-log'], {
  cwd: backend, env, windowsHide: true, stdio: 'inherit',
})
const vite = await createServer({
  root: join(root, 'frontend'),
  server: { host: '127.0.0.1', port: 5196, strictPort: true, proxy: { '/api': api } },
})
const { chromium, request } = await import(pathToFileURL(resolve(playwright)).href)
let browser
let lecturer
try {
  await vite.listen()
  await ready(api + '/api/v1/health')
  lecturer = await request.newContext({ baseURL: api + '/api/v1/' })
  const auth = await lecturer.post('auth/login', { headers: login, data: { email: 'lecturer@example.test', password } })
  assert.equal(auth.status(), 200)
  const headers = { 'X-CSRF-Token': (await auth.json()).csrf_token }
  const { topics } = await (await lecturer.get('courses/' + courseId)).json()
  const topic = topics.find(item => item.title === 'Subnetting')
  const material = await lecturer.post('materials', {
    headers, multipart: { title: 'Subnetting reference', course_id: courseId, topic_id: topic.id, student_visible: 'true',
      file: { name: 'subnetting.pdf', mimeType: 'application/pdf', buffer: await readFile(pdf) } },
  })
  assert.equal(material.status(), 201, await material.text())
  const draft = await lecturer.post('missions', {
    headers, data: { title: 'Subnetting mission', course_id: courseId, topic_id: topic.id,
      due_at: new Date(Date.now() + 86400000).toISOString(), instructions: 'Explain the network and broadcast addresses.' },
  })
  assert.equal(draft.status(), 201, await draft.text())
  const published = await lecturer.post('missions/' + (await draft.json()).id + '/publish', { headers })
  assert.equal(published.status(), 200, await published.text())

  browser = await chromium.launchPersistentContext(join(run, 'chrome'), {
    executablePath: chrome, headless: true, viewport: { width: 1440, height: 960 },
  })
  const page = browser.pages()[0] ?? await browser.newPage()
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.goto(ui)
  await page.getByLabel('Email address').fill('maya.chen@example.test')
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('heading', { name: 'Welcome, Maya Chen' }).waitFor()
  await page.getByRole('link', { name: 'Open course NET302' }).click()
  await page.getByRole('heading', { name: 'Network Design and Management', exact: true }).waitFor()
  const downloads = await page.getByRole('link', { name: 'Download Subnetting reference' }).getAttribute('href')
  assert.equal((await page.request.get(ui + downloads)).status(), 200)
  await page.getByRole('link', { name: 'Missions', exact: true }).click()
  await page.getByRole('link', { name: 'Subnetting mission', exact: true }).click()
  await page.getByRole('button', { name: 'Start mission' }).click()
  await page.getByLabel('Written response').fill('The first address identifies the network. The last is its broadcast address.')
  await page.getByRole('button', { name: 'Submit response' }).click()
  await page.getByText('Response submitted.', { exact: true }).waitFor()
  await page.getByRole('link', { name: 'Practice', exact: true }).click()
  for (const choice of ['192.0.2.32', '192.0.2.63', '30']) {
    const radios = page.getByRole('radio', { name: choice, exact: true })
    await radios.nth(choice === '192.0.2.63' ? 1 : 0).check()
  }
  await page.getByRole('button', { name: 'Submit answers' }).click()
  await page.getByRole('status').getByText('3 of 3 correct', { exact: true }).waitFor()
  await page.getByRole('link', { name: 'Progress', exact: true }).click()
  await page.getByRole('button', { name: 'Check for estimates' }).click()
  await page.getByText('Personal mastery estimates are unavailable on this server.').waitFor()
  report.push('shared sign-in, authorized PDF, mission submission, and quiz scoring')

  for (const [width, height, theme] of [[1440, 960, 'light'], [1440, 960, 'dark'], [820, 1180, 'light'], [390, 844, 'light'], [390, 844, 'dark']]) {
    await page.setViewportSize({ width, height })
    const profile = page.getByRole('button', { name: 'Student profile' })
    await profile.click()
    const themeLabel = theme === 'dark' ? 'Dark' : 'Light'
    await page.getByRole('group', { name: 'Color theme' }).getByRole('button', { name: themeLabel, exact: true }).click()
    await page.keyboard.press('Escape')
    await page.getByRole('link', { name: 'Learn', exact: true }).click()
    await page.getByRole('heading', { name: 'Weekly topics' }).waitFor()
    assert.equal(await page.locator('html').getAttribute('data-theme'), theme)
    assert.equal(await page.locator('#student-main').evaluate(element => element.scrollWidth <= element.clientWidth), true)
    if (width <= 1000) {
      await page.getByRole('button', { name: 'Open student navigation' }).click()
      await page.getByRole('dialog').getByRole('link', { name: 'Overview' }).click()
    } else {
      await page.getByRole('link', { name: 'Overview', exact: true }).click()
    }
    await page.getByRole('heading', { name: 'Welcome, Maya Chen' }).waitFor()
    await page.getByText('Completed missions', { exact: true }).waitFor()
    await page.screenshot({ path: join(run, width + '-' + theme + '.png') })
    await page.goto(ui + course)
    await page.getByRole('heading', { name: 'Weekly topics' }).waitFor()
    report.push(width + ' × ' + height + ' ' + theme)
  }

  await page.getByRole('link', { name: 'Personal Agent', exact: true }).click()
  await page.getByRole('button', { name: 'Activate personal agent' }).click()
  await page.getByLabel('Lecture revision topic').selectOption(topic.id)
  await page.getByRole('button', { name: 'New conversation' }).click()
  const question = 'How do I find a subnet broadcast address?'
  await page.getByLabel('Ask a course question').fill(question)
  await page.getByRole('button', { name: 'Send message' }).click()
  await page.getByText('Demo response', { exact: true }).waitFor()
  await page.reload()
  await page.getByLabel('Lecture revision topic').selectOption(topic.id)
  await page.getByRole('button', { name: /^Subnetting · / }).click()
  await page.getByText(question, { exact: false }).waitFor()
  await page.getByText('Demo response', { exact: true }).waitFor()
  await page.getByRole('link', { name: 'Memory and privacy', exact: true }).click()
  await page.getByLabel('Remember verified learning observations').check()
  await page.getByRole('button', { name: 'Save preferences' }).click()
  await page.getByText('Privacy preferences saved.').waitFor()
  const preferences = await (await page.request.get(ui + '/api/v1' + course + '/agent/preferences')).json()
  assert.equal(preferences.collect_memory, true)
  assert.equal(preferences.share_lecturer, false)
  await page.getByRole('link', { name: 'Learning plan', exact: true }).click()
  await page.getByLabel('Lecture revision topic').selectOption(topic.id)
  await page.getByRole('button', { name: 'Generate plan' }).click()
  await page.getByText('Calculate IPv4 network addresses, broadcast addresses, and usable host ranges.', { exact: true }).waitFor()
  report.push('real Module 3 activation, persistent chat, plans and consent with its labeled mock provider')

  await page.route('**/api/v1' + course + '/progress', route => route.fulfill({ json: {
    notice: 'Synthetic demo evidence', as_of: '2026-12-07', data_provenance: ['synthetic'],
    concepts: [{ id: 'demo', name: 'Network boundaries', mastery: 0.8, level: 'strong', attempts: 2 }],
    suggestions: [],
  } }))
  await page.getByRole('link', { name: 'Progress', exact: true }).click()
  await page.getByRole('button', { name: 'Check for estimates' }).click()
  await page.getByText('Synthetic demo evidence').waitFor()
  assert.equal(await page.getByRole('meter').getAttribute('value'), '0.8')
  report.push('estimated mastery with a labeled analytics contract fixture')

  await page.getByRole('button', { name: 'Student profile' }).click()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await page.getByLabel('Email address').fill('lecturer@example.test')
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL('**/lecturer')
  assert.deepEqual(errors, [])
  console.log(report.join('\n'))
  console.log('Screenshots saved in ' + run)
} finally {
  await browser?.close()
  await lecturer?.dispose()
  await vite.close()
  server.kill()
}
