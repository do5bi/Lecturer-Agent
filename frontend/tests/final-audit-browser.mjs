const viewports = [[1920, 1080], [1440, 900], [1280, 720], [834, 1112], [390, 844], [320, 568]]
const pages = ['','/courses','/materials','/students','/missions','/policies','/agent','/recommendations','/notifications','/settings']

async function screenshot(mcp, name) {
  const output = process.env.LECTURER_AGENT_BROWSER_OUTPUT ?? '.local/phase-5'
  const r = await mcp.send('tools/call', {
    name: 'browser_take_screenshot', arguments: { filename: output + '/' + name + '.png', scale: 'css' },
  })
  if (r.isError) throw new Error('Could not save audit screenshot')
}

export async function verifyAudit({ web, run, mcp, password, course, alternate }) {
  await run(async (page, data) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto(data.web + '/lecturer/settings')
    await page.getByRole('heading', { name: 'Settings', exact: true }).waitFor()
    await page.goto(data.web + '/lecturer/notifications')
    await page.getByRole('button', { name: 'Lecturer profile' }).click()
    await page.getByRole('button', { name: 'Sign out', exact: true }).click()
    await page.getByRole('heading', { name: 'Sign in to your workspace' }).waitFor()
    await page.goBack()
    await page.getByRole('heading', { name: 'Sign in to your workspace' }).waitFor()
    if (await page.getByRole('navigation', { name: 'Lecturer navigation' }).count()) throw Error('Back displayed protected workspace after logout')
  }, { web })
  await screenshot(mcp, 'sign-in-1440-light')
  await run(async (page, data) => {
    const email = page.getByLabel('Email address', { exact: true })
    const password = page.getByLabel('Password', { exact: true })
    await email.fill('lecturer@example.test')
    await password.fill('wrong fictional test password')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.getByText('Email or password is incorrect.').waitFor()
    const show = page.getByRole('button', { name: 'Show password', exact: true })
    if (await show.count()) {
      await show.press('Enter')
      if (await password.getAttribute('type') !== 'text') throw Error('Password remains obscured')
      await page.getByRole('button', { name: 'Hide password', exact: true }).press('Space')
      if (await password.getAttribute('type') !== 'password') throw Error('Password remains visible')
    }
    await password.fill(data.password)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.getByRole('navigation', { name: 'Lecturer navigation' }).waitFor()
    page.__auditErrors = []
    page.on('pageerror', error => page.__auditErrors.push(error.message))
    page.on('console', message => { if (message.type() === 'error') page.__auditErrors.push(message.text()) })
  }, { password })
  console.log('PASS invalid sign-in, logout and Back privacy, and valid login')

  for (const [width, height] of viewports) {
    for (const theme of ['light', 'dark']) {
      const result = await run(async (page, input) => {
        await page.setViewportSize({ width: input.width, height: input.height })
        await page.emulateMedia({ colorScheme: input.theme, reducedMotion: 'reduce' })
        const readings = []
        for (const path of input.pages) {
          const url = input.web + '/lecturer' + path
          const started = Date.now()
          const response = await page.goto(url)
          const heading = page.locator('main h1')
          await heading.first().waitFor()
          await page.waitForFunction(theme => document.documentElement.dataset.theme === theme, input.theme)
          await page.locator('.course-button').getByText('Network Design and Management').waitFor()
          const readyMs = Math.round(Date.now() - started)
          const shape = await page.evaluate(() => {
            const main = document.querySelector('main')
            const topbar = document.querySelector('.topbar')
            const offenders = [...main.querySelectorAll('button,input,select,a')].filter(node => {
              const r = node.getBoundingClientRect()
              return r.width && r.right > innerWidth + 2 && r.y >= topbar.getBoundingClientRect().bottom
            }).map(node => [node.className, node.textContent.trim().slice(0, 35)]).slice(0, 4)
            return [innerWidth, main.scrollWidth - main.clientWidth, offenders]
          })
          readings.push([path || '/', response.status(), await heading.first().innerText(), readyMs, shape])
        }
        if (input.width <= 390) {
          await page.getByRole('button', { name: 'Open navigation' }).press('Enter')
          const nav = page.getByRole('navigation', { name: 'Lecturer navigation' })
          if (await nav.getByRole('link', { name: /^(Settings|Notifications|Preferences)$/ }).count()) throw Error('Duplicate mobile navigation')
          await page.keyboard.press('Escape')
          if (!(await page.getByRole('button', { name: 'Open navigation' }).evaluate(node => document.activeElement === node))) {
            throw Error('Mobile drawer did not restore focus')
          }
        }
        if (input.width === 1440) {
          await page.getByRole('button', { name: 'Collapse sidebar' }).click()
          const nav = page.getByRole('navigation', { name: 'Lecturer navigation' })
          if (await nav.getByRole('link', { name: /^(Settings|Notifications|Preferences)$/ }).count()) throw Error('Duplicate collapsed navigation')
          await page.getByRole('button', { name: 'Expand sidebar' }).click()
        }
        return { viewport: input.width + 'x' + input.height, theme: input.theme, readings }
      }, { web, width, height, theme, pages })
      const text = result.content.find(item => item.type === 'text').text
      console.log('MATRIX ' + text.split('### Result\n')[1].split('\n###')[0].trim())
      if (width === 1440 || width === 390) {
        await run(async (page, input) => {
          await page.goto(input.web + '/lecturer')
          await page.getByRole('heading', { name: 'Agent briefing' }).waitFor()
        }, { web })
        await screenshot(mcp, 'overview-' + width + '-' + theme)
        await run(async (page, input) => {
          await page.goto(input.web + '/lecturer/settings')
          await page.getByRole('heading', { name: 'Settings', exact: true }).waitFor()
        }, { web })
        await screenshot(mcp, 'settings-' + width + '-' + theme)
      }
    }
  }

  await run(async (page, input) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto(input.web + '/lecturer?course_id=' + input.course)
    const switcher = page.getByRole('button', { name: 'Switch course' })
    await switcher.press('Enter')
    const alternate = page.getByRole('link', { name: /Fictional applied networks/ })
    await alternate.click()
    await page.waitForURL('**course_id=' + input.alternate)
    await page.goBack()
    await page.waitForURL('**course_id=' + input.course)
    await switcher.getByText('Network Design and Management').waitFor()
    await page.getByRole('button', { name: 'Search workspace' }).press('Enter')
    const search = page.getByRole('combobox', { name: 'Search destinations' })
    await search.fill('notifications')
    await search.press('ArrowDown')
    await search.press('Enter')
    await page.getByRole('heading', { name: 'Notifications', exact: true }).waitFor()
    if (page.__auditErrors.length) throw Error(page.__auditErrors.join('\n'))
  }, { web, course: course.id, alternate: alternate.id })
  console.log('PASS course switching with Back, keyboard search and console checks')
  await verifyAuditTabs({ web, run, course })
}

export async function verifyAuditTabs({ web, run, course }) {
  await run(async (page, input) => {
    await page.goto(input.web + '/lecturer/notifications')
    await page.getByRole('heading', { name: 'Notifications', exact: true }).waitFor()
    const prefix = input.web + '/api/v1'
    const session = await (await page.request.get(prefix + '/auth/session')).json()
    const created = await page.request.post(prefix + '/missions', {
      headers: { 'X-CSRF-Token': session.csrf_token }, data: {
        course_id: input.course, title: 'Fictional cross-tab deadline',
        due_at: new Date(Date.now() + 86400000).toISOString(),
      },
    })
    if (!created.ok()) throw Error('Could not create the cross-tab test mission')
    const mission = await created.json()
    const key = '/lecturer/missions/' + mission.id
    const other = await page.context().newPage()
    try {
      await other.goto(input.web + '/lecturer/notifications')
      const unseen = other.locator('.inbox-history .inbox-row.is-unread a[href="' + key + '"]')
      await unseen.waitFor()
      await page.bringToFront()

      const bell = page.getByRole('button', { name: 'Notifications', exact: true })
      await bell.click()
      const row = page.getByRole('region', { name: 'Notification center' }).locator('.inbox-row.is-unread')
        .filter({ has: page.locator('a[href="' + key + '"]') })
      await row.getByRole('button', { name: /Mark as read/ }).click()
      await row.waitFor({ state: 'detached' })
      await other.bringToFront()
      await other.getByRole('button', { name: 'Notifications', exact: true }).click()
      await unseen.waitFor({ state: 'detached' })
      await other.locator('.inbox-history .inbox-row:not(.is-unread) a[href="' + key + '"]').waitFor()
    } finally {
      await other.close()
    }
  }, { web, course: course.id })
  console.log('PASS notification read state propagates to a second tab after refresh')
}
