import assert from 'node:assert/strict'
import { execFileSync, spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { mkdir, mkdtemp, readFile, readdir, rename, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath, pathToFileURL } from 'node:url'

const root = fileURLToPath(new URL('../../', import.meta.url))
const frontend = resolve(root, 'frontend')
const backend = resolve(root, 'backend')
const output = resolve(root, '.local/phase-5/business')
const python = resolve(backend, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python')
const playwright = resolve(root, process.env.PLAYWRIGHT_MODULE || '.local/design-toolkit/node_modules/playwright/index.mjs')
const { chromium } = await import(pathToFileURL(playwright))
const apiPort = process.env.PHASE5_BUSINESS_API_PORT || '8025'
const webPort = process.env.PHASE5_BUSINESS_WEB_PORT || '5195'
const api = 'http://127.0.0.1:' + apiPort
const web = 'http://127.0.0.1:' + webPort
const email = 'lecturer@example.test'
const password = randomBytes(20).toString('hex')

await mkdir(output, { recursive: true })
const scratch = await mkdtemp(resolve(output, 'run-'))
const env = {
  ...process.env,
  LECTURER_AGENT_AI_PROVIDER: 'disabled',
  LECTURER_AGENT_SESSION_COOKIE_SECURE: 'false',
  LECTURER_AGENT_DATABASE_URL: 'sqlite:///' + resolve(scratch, 'audit.sqlite3').replaceAll('\\', '/'),
  LECTURER_AGENT_MATERIAL_STORAGE_DIR: resolve(scratch, 'materials'),
  LECTURER_AGENT_DEV_PASSWORD: password,
  PYTHONPATH: backend,
}

function launch(command, args, cwd) {
  return spawn(command, args, { cwd, env, stdio: 'ignore', windowsHide: true })
}

async function healthy(url, process) {
  for (let attempt = 0; attempt < 60 && process.exitCode === null; attempt++) {
    if ((await fetch(url, { signal: AbortSignal.timeout(1500) }).catch(() => null))?.ok) return
    await delay(200)
  }
  throw new Error('Unavailable isolated service: ' + url)
}

const fixtures = execFileSync(python, ['-c', [
  'from test_materials import pdf_bytes, office_bytes',
  'import base64, json',
  'print(json.dumps({kind: base64.b64encode(data).decode() for kind, data in {',
  '"pdf": pdf_bytes(), "replacement": pdf_bytes(250), "docx": office_bytes("docx"), "pptx": office_bytes("pptx")',
  '}.items()}))',
].join('\n')], { cwd: resolve(backend, 'tests'), env, windowsHide: true, encoding: 'utf-8' })
const files = JSON.parse(fixtures)
for (const command of [['alembic', 'upgrade', 'head'], ['app.seed_development']]) {
  execFileSync(python, ['-m', ...command], { cwd: backend, env, windowsHide: true })
}
execFileSync(python, ['-c', [
  'import os',
  'from sqlalchemy.orm import Session',
  'from app.api.auth import passwords',
  'from app.core.config import Settings',
  'from app.core.database import build_engine',
  'from app.core.identity import User',
  'engine = build_engine(Settings().database_url)',
  'with Session(engine) as db:',
  '    for role in ("student", "lecturer"):',
  '        db.add(User(email=role + ".audit@example.test", display_name="Fictional audit " + role, role=role,',
  '                    password_hash=passwords.hash(os.environ["LECTURER_AGENT_DEV_PASSWORD"])))',
  '    db.commit()',
  'engine.dispose()',
].join('\n')], { cwd: backend, env, windowsHide: true })
const config = resolve(scratch, 'vite.config.mjs')
await writeFile(config, 'export default { preview: { proxy: { "/api": "' + api + '" } } }\n')
const server = launch(python, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', apiPort, '--loop', 'asyncio', '--http', 'h11'], backend)
const vite = launch(process.execPath, [resolve(frontend, 'node_modules/vite/bin/vite.js'), 'preview', '--host', '127.0.0.1', '--port', webPort, '--strictPort', '--config', config], frontend)

let browser
try {
  await Promise.all([healthy(api + '/api/v1/health', server), healthy(web + '/lecturer', vite)])
  browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_BROWSER || 'msedge', headless: true })
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true })
  const page = await context.newPage()
  page.setDefaultTimeout(7000)
  const consoleErrors = []
  page.on('pageerror', error => consoleErrors.push(error.message))
  page.on('console', entry => { if (['error', 'warning'].includes(entry.type())) consoleErrors.push(entry.text()) })
  const field = name => page.getByLabel(name, { exact: true })
  const button = name => page.getByRole('button', { name, exact: true })
  const link = name => page.getByRole('link', { name, exact: true })
  const heading = name => page.getByRole('heading', { level: 1, name, exact: true })
  const visit = location => page.goto(web + location)
  const screenshot = name => page.screenshot({ path: resolve(scratch, name + '.png'), animations: 'disabled' })
  async function confirm(action) {
    await button(action).click()
    await page.getByRole('dialog').getByRole('button', { name: action, exact: true }).click()
    await page.getByRole('dialog').waitFor({ state: 'hidden' })
  }
  async function apiRead(path) {
    const response = await page.request.get(web + '/api/v1' + path)
    assert.equal(response.status(), 200, path)
    return response.json()
  }
  async function checkVisible(locator) { await locator.waitFor() }

  await visit('/lecturer/courses/new')
  await checkVisible(heading('Sign in to your workspace'))
  await field('Email address').fill(email)
  await field('Password').fill(password)
  await button('Sign in').click()
  await checkVisible(heading('Create a course'))
  await field('Course name').fill('Fictional Routing Lab')
  await field('Course code').fill('AUD501')
  await field('Academic year').fill('2026/2027')
  await field('Description').fill('Practice comparing two fictional network routes.')
  await button('Create course').click()
  await checkVisible(heading('Fictional Routing Lab'))
  const coursePath = new URL(page.url()).pathname
  const courseId = coursePath.split('/').at(-1)
  await link('Edit course').click()
  await field('Description').fill('Compare fictional routes and explain the chosen route.')
  await button('Save changes').click()
  await checkVisible(page.getByText('Compare fictional routes and explain the chosen route.', { exact: true }))
  await button('Weekly topics').click()
  const addTopic = button('Add weekly topic')
  await addTopic.focus()
  await page.keyboard.press('Enter')
  await page.getByRole('dialog').waitFor()
  assert.equal(await field('Topic title').evaluate(node => node === document.activeElement), true)
  await page.keyboard.press('Escape')
  await page.getByRole('dialog').waitFor({ state: 'hidden' })
  assert.equal(await addTopic.evaluate(node => node === document.activeElement), true)
  await addTopic.click()
  await field('Topic title').fill('Fictional route comparison')
  await field('Week number').fill('2')
  await field('Weekly content').fill('Compare two example routing choices.')
  await button('Save topic').click()
  await checkVisible(page.getByRole('heading', { name: 'Fictional route comparison' }))
  await button('Learning objectives').click()
  await button('Add learning objective').click()
  await field('Learning objective').fill('Explain the chosen route using the example table.')
  await button('Save objective').click()
  await checkVisible(page.getByRole('heading', { name: 'Explain the chosen route using the example table.' }))
  await page.goBack()
  await checkVisible(page.getByRole('heading', { name: 'Fictional route comparison' }))
  const plan = await apiRead('/courses/' + courseId)
  assert.equal(plan.topics.length, 1)
  assert.equal(plan.objectives.length, 1)
  await visit('/lecturer/courses')
  await field('Search courses').fill('AUD501')
  await checkVisible(page.getByRole('link', { name: /Fictional Routing Lab, AUD501/ }))
  await page.getByRole('link', { name: /NET302/ }).waitFor({ state: 'hidden' })
  console.log('PASS course creation, editing, search, topic and objective creation, keyboard modal focus, and history')

  const uploadPath = '/lecturer/materials/upload?course_id=' + courseId + '&topic_id=' + plan.topics[0].id
  await visit(uploadPath)
  await field('Material title').fill('Fictional worksheet')
  assert.equal((await apiRead('/materials/limits')).max_upload_bytes, 20 * 1024 * 1024)
  const oversized = Buffer.alloc(20 * 1024 * 1024 + 1)
  await field('File').setInputFiles({ name: 'oversized-fictional.pdf', mimeType: 'application/pdf', buffer: oversized })
  await checkVisible(page.getByText('Choose a file no larger than 20 MB.'))
  assert.equal(await button('Upload material').isDisabled(), true, 'Oversized file leaves submit enabled')
  console.log('PASS oversized-file notice and disabled submit')
  await screenshot('oversized-material')
  await field('File').setInputFiles({ name: 'worksheet.pdf', mimeType: 'application/pdf', buffer: Buffer.from(files.pdf, 'base64') })
  assert.equal(await button('Upload material').isEnabled(), true, 'Valid replacement must re-enable submit')
  await button('Upload material').click()
  await checkVisible(page.getByRole('heading', { name: 'Fictional worksheet' }))
  await field('Search by title').fill('Fictional worksheet')
  const downloadLink = link('Download Fictional worksheet')
  await checkVisible(downloadLink)
  const pendingDownload = page.waitForEvent('download')
  await downloadLink.click()
  const pdfSaved = await pendingDownload
  assert.equal(pdfSaved.suggestedFilename(), 'worksheet.pdf')
  assert.deepEqual(await readFile(await pdfSaved.path()), Buffer.from(files.pdf, 'base64'))
  await button('Preview Fictional worksheet').click()
  await page.getByRole('dialog').waitFor()
  assert.match(await page.getByRole('dialog').locator('iframe').getAttribute('src'), /\/file\?preview=true$/)
  await page.keyboard.press('Escape')
  await page.getByRole('dialog').waitFor({ state: 'hidden' })
  await field('File type').selectOption('pptx')
  await checkVisible(page.getByRole('heading', { name: 'No matching materials' }))
  await field('File type').selectOption('pdf')
  await checkVisible(downloadLink)
  await link('Edit Fictional worksheet').click()
  await field('Replacement file (optional)').setInputFiles({ name: 'revised.pdf', mimeType: 'application/pdf', buffer: Buffer.from(files.replacement, 'base64') })
  await button('Save changes').click()
  await checkVisible(page.getByText('revised.pdf', { exact: true }))
  const materials = await apiRead('/materials?course_id=' + courseId)
  assert.equal(materials[0].topic_id, plan.topics[0].id)
  assert.equal(materials[0].original_filename, 'revised.pdf')
  const storage = resolve(scratch, 'materials')
  const storageKeys = await readdir(storage)
  assert.equal(storageKeys.length, 1, 'Original storage file must be retired after replacement')
  const stored = resolve(storage, storageKeys[0])
  const moved = resolve(scratch, 'removed-file-test')
  await rename(stored, moved)
  try {
    const response = await page.request.get(web + '/api/v1/materials/' + materials[0].id + '/file')
    assert.equal(response.status(), 404)
    assert.equal((await response.json()).detail, 'The stored file is unavailable.')
  } finally {
    await rename(moved, stored)
  }
  await button('Delete Fictional worksheet').click()
  await page.getByRole('dialog').getByRole('button', { name: 'Delete material', exact: true }).click()
  await checkVisible(page.getByRole('heading', { name: /No (matching|learning) materials/ }))
  assert.deepEqual(await apiRead('/materials?course_id=' + courseId), [])
  assert.deepEqual(await readdir(storage), [], 'Deleting the record must remove the stored file')
  const supportedOffice = [
    ['docx', 'Fictional Word worksheet', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'],
    ['pptx', 'Fictional presentation', 'application/vnd.openxmlformats-officedocument.presentationml.presentation'],
  ]
  if (process.env.PHASE5_LEGACY_FIXTURE_DIR) {
    for (const [kind, mime] of [['doc', 'application/msword'], ['ppt', 'application/vnd.ms-powerpoint']]) {
      files[kind] = (await readFile(resolve(process.env.PHASE5_LEGACY_FIXTURE_DIR, 'legacy-fictional.' + kind))).toString('base64')
      supportedOffice.push([kind, 'Fictional legacy ' + kind.toUpperCase() + ' fixture', mime])
    }
  }
  for (const [extension, title, mime] of supportedOffice) {
    await visit(uploadPath)
    await field('Material title').fill(title)
    await field('File').setInputFiles({ name: 'worksheet.' + extension, mimeType: mime, buffer: Buffer.from(files[extension], 'base64') })
    await button('Upload material').click()
    await checkVisible(page.getByRole('heading', { name: title, exact: true }))
    const nextDownload = page.waitForEvent('download')
    await link('Download ' + title).click()
    const saved = await nextDownload
    assert.equal(saved.suggestedFilename(), 'worksheet.' + extension)
    assert.deepEqual(await readFile(await saved.path()), Buffer.from(files[extension], 'base64'))
    assert.equal(await button('Preview ' + title).count(), 0)
  }
  console.log('PASS PDF upload, preview, download, replacement, cleanup, missing-file response, deletion, search, topic and file type; download-only ' + supportedOffice.map(([kind]) => kind.toUpperCase()).join(', '))

  await visit('/lecturer/students/enroll?course_id=' + courseId)
  await checkVisible(heading('Enroll student'))
  await field('Student email').fill('maya.chen@example.test')
  await button('Find student').click()
  await button('Confirm enrollment').click()
  await checkVisible(heading('Maya Chen'))
  const enrollmentPath = new URL(page.url()).pathname
  await button('Remove enrollment for Maya Chen').click()
  await page.getByRole('dialog').getByRole('button', { name: 'Remove enrollment', exact: true }).click()
  await checkVisible(page.getByText('Enrollment removed.', { exact: true }))
  await button('Restore enrollment for Maya Chen').click()
  await page.getByRole('dialog').getByRole('button', { name: 'Restore enrollment', exact: true }).click()
  await checkVisible(page.getByText('Enrollment restored.', { exact: true }))
  await visit('/lecturer/students?course_id=' + courseId)
  await field('Search name or email').fill('Maya')
  await checkVisible(page.getByRole('link', { name: 'View profile for Maya Chen in AUD501' }))
  await field('Enrollment status').selectOption('removed')
  assert.deepEqual(await apiRead('/enrollments?course_id=' + courseId + '&status=removed'), [])
  assert.equal((await apiRead('/enrollments?course_id=' + courseId + '&status=active')).length, 1)
  console.log('PASS student lookup, enrollment, removal, restoration, filtering and authoritative active count')

  await visit('/lecturer/missions/new?course_id=' + courseId)
  await field('Mission title').fill('Fictional routing comparison mission')
  await field('Instructions').fill('Compare both fictional routes and explain your result.')
  await field('Weekly topic (optional)').selectOption(plan.topics[0].id)
  await field('Due date and time').fill(new Date(Date.now() + 86400000).toISOString().slice(0, 16))
  await page.getByRole('checkbox', { name: 'Explain the chosen route using the example table.' }).check()
  await button('Save draft').click()
  await checkVisible(heading('Fictional routing comparison mission'))
  const missionPath = new URL(page.url()).pathname
  const missionId = missionPath.split('/').at(-1)
  await link('Edit mission').click()
  await field('Instructions').fill('Compare two fictional routes and justify your choice.')
  await button('Save draft').click()
  await checkVisible(page.getByText('Compare two fictional routes and justify your choice.', { exact: true }))
  await link('Course academic policies').click()
  await checkVisible(heading('Academic policies'))
  assert.equal(await page.locator('.policy-activity').count(), 8)
  await link('Official Quizzes').click()
  await checkVisible(heading('Official Quizzes'))
  assert.equal(await field('AI assistance level').locator('option:not([disabled])').count(), 4)
  await field('AI assistance level').selectOption('full_assistance')
  await button('Review changes').click()
  await page.getByRole('dialog').getByRole('button', { name: 'Save policy', exact: true }).click()
  await checkVisible(page.getByText('Policy saved.', { exact: true }))
  const policies = await apiRead('/academic-policies/' + courseId)
  for (const activity of ['official_quizzes', 'midterm_examinations', 'final_examinations']) {
    assert.equal(policies.policies.find(item => item.activity === activity).effective.level, 'disabled')
  }
  assert.equal(policies.policies.find(item => item.activity === 'official_quizzes').configured_level, 'full_assistance')
  await confirm('Restore defaults')
  assert.equal((await apiRead('/academic-policies/' + courseId)).policies.find(item => item.activity === 'official_quizzes').configured_level, null)
  await visit(missionPath)
  await confirm('Publish mission')
  await checkVisible(page.getByText('Mission published.', { exact: true }))
  const published = await apiRead('/missions/' + missionId)
  assert.equal(published.status, 'published')
  assert.equal(published.topic_id, plan.topics[0].id)
  assert.equal(published.objectives[0].id, plan.objectives[0].id)
  assert.equal((await apiRead('/courses/' + courseId)).objectives[0].text, plan.objectives[0].text)
  await visit('/lecturer?course_id=' + courseId)
  await checkVisible(link('Fictional routing comparison mission'))
  await visit(missionPath)
  await confirm('Archive mission')
  await confirm('Restore to draft')
  assert.equal((await apiRead('/missions/' + missionId)).status, 'draft')
  console.log('PASS mission draft, edit, publish, dashboard visibility, archive and restore; eight policy categories, four levels, guarded assessment, restore defaults')

  await visit(coursePath)
  await confirm('Archive course')
  await checkVisible(page.getByText('This course is archived. Restore it to edit course information, topics, or objectives.'))
  assert.equal(await link('Edit course').count(), 0)
  await visit(missionPath)
  await checkVisible(page.getByText('Restore this course to make mission changes.'))
  assert.equal(await button('Publish mission').count(), 0)
  await visit(enrollmentPath)
  await checkVisible(heading('Maya Chen'))
  assert.equal(await button('Remove enrollment for Maya Chen').count(), 0)
  await visit('/lecturer/policies?course_id=' + courseId)
  await checkVisible(page.getByText(/This course is archived. Restore it to edit policies/))
  assert.equal(await button('Restore defaults').count(), 0)
  await visit(coursePath)
  await confirm('Restore course')
  await checkVisible(link('Edit course'))
  console.log('PASS archived course reads, blocked mutation controls and restoration')

  const privateMaterials = await apiRead('/materials?course_id=' + courseId)
  const ownershipPaths = [
    '/courses/' + courseId, '/materials/' + privateMaterials[0].id + '/file',
    '/enrollments/' + enrollmentPath.split('/').at(-1), '/missions/' + missionId, '/academic-policies/' + courseId,
  ]
  for (const [role, expected] of [['lecturer', 404], ['student', 403]]) {
    const isolated = await browser.newContext()
    try {
      const login = await isolated.request.post(web + '/api/v1/auth/login', {
        data: { email: role + '.audit@example.test', password }, headers: { 'X-Lecturer-Request': '1' },
      })
      assert.equal(login.status(), 200)
      if (role === 'lecturer') {
        const csrf = (await login.json()).csrf_token
        const own = await isolated.request.post(web + '/api/v1/courses', {
          data: { name: 'Fictional separate course', code: 'AUD502', semester: 'Semester 1', academic_year: '2026/2027' },
          headers: { 'X-CSRF-Token': csrf },
        })
        assert.equal(own.status(), 201)
        const denied = await isolated.newPage()
        await denied.goto(web + coursePath)
        await denied.getByRole('alert').filter({ hasText: 'Course not found.' }).waitFor({ timeout: 7000 })
      }
      for (const path of ownershipPaths) {
        assert.equal((await isolated.request.get(web + '/api/v1' + path)).status(), expected, role + ' ' + path)
      }
    } finally {
      await isolated.close()
    }
  }
  console.log('PASS independent lecturer and student sessions could not read the owner’s course, material file, enrollment, mission, or policy')

  const views = [
    ['courses', '/lecturer/courses'],
    ['materials', '/lecturer/materials?course_id=' + courseId],
    ['students', '/lecturer/students?course_id=' + courseId],
    ['missions', '/lecturer/missions?course_id=' + courseId],
    ['policies', '/lecturer/policies?course_id=' + courseId],
  ]
  for (const theme of ['light', 'dark']) {
    await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' })
    await page.waitForFunction(expected => document.documentElement.dataset.theme === expected, theme)
    for (const [width, height] of [[1920, 1080], [1440, 900], [1280, 720], [834, 1112], [390, 844], [320, 568]]) {
      await page.setViewportSize({ width, height })
      const failures = []
      for (const [name, url] of views) {
        await visit(url)
        await page.locator('#workspace-title').waitFor()
        await page.waitForFunction(() => !document.querySelector('main [role=status]')?.textContent.startsWith('Loading'))
        const overflow = await page.evaluate(() => {
          const main = document.querySelector('main')
          return Math.max(document.documentElement.scrollWidth - innerWidth, main.scrollWidth - main.clientWidth)
        })
        if (overflow > 1) failures.push(name + ':' + overflow + 'px')
        if (width === 1440 || width === 390 || overflow > 1) await screenshot(theme + '-' + width + '-' + name)
      }
      console.log('LAYOUT', theme, width, height, failures.length ? failures.join(', ') : 'no horizontal overflow on five pages')
    }
  }
  console.log('CONSOLE', JSON.stringify(consoleErrors))
  assert.deepEqual(consoleErrors.filter(value => !/^Failed to load resource: .*status of 401 \(Unauthorized\)$/.test(value)), [])
  console.log('Artifacts: ' + scratch)
} finally {
  await browser?.close()
  vite.kill()
  server.kill()
}
