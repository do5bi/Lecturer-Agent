async function capture(mcp, name) {
  const folder = process.env.LECTURER_AGENT_BROWSER_OUTPUT ?? '.local/agent-browser'
  const result = await mcp.send('tools/call', {
    name: 'browser_take_screenshot', arguments: { filename: folder + '/' + name + '.png', scale: 'css' },
  })
  if (result.isError) throw new Error('Screenshot failed: ' + name)
}

export async function captureBefore({ web, run, mcp }) {
  for (const [path, title] of [['settings', 'Settings'], ['notifications', 'Notifications']]) {
    await run(async (page, input) => {
      await page.setViewportSize({ width: 1440, height: 900 })
      await page.goto(input.web + '/lecturer/' + input.path)
      await page.getByRole('heading', { name: input.title, exact: true }).waitFor()
    }, { web, path, title })
    await capture(mcp, 'before-' + path)
  }
}

const sizes = [[1920, 1080], [1440, 900], [834, 1112], [390, 844]]
const themes = ['light', 'dark']

async function verifyLayout(run, input) {
  await run(async (page, config) => {
    const overflow = await page.evaluate(() => {
      const main = document.querySelector('main')
      return document.documentElement.scrollWidth > innerWidth || main.scrollWidth > main.clientWidth
    })
    if (overflow) throw Error('Horizontal overflow')
    if (await page.getByText(/Checking API and database|API and database connected|API or database unavailable/).count()) {
      throw Error('Developer connectivity text is visible')
    }
    const selected = page.getByRole('group', { name: config.group }).locator('button[aria-pressed="true"]')
    const contrast = await selected.evaluate(node => {
      function luminance(color) {
        const rgb = color.match(/[\d.]+/g).slice(0, 3).map(value => {
          const channel = Number(value) / 255
          return channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4
        })
        return rgb[0] * .2126 + rgb[1] * .7152 + rgb[2] * .0722
      }
      const active = getComputedStyle(node)
      const inactive = getComputedStyle(node.parentElement.querySelector('[aria-pressed="false"]'))
      const foreground = luminance(active.color)
      const background = luminance(active.backgroundColor)
      return {
        ratio: (Math.max(foreground, background) + .05) / (Math.min(foreground, background) + .05),
        distinct: active.backgroundColor !== inactive.backgroundColor,
      }
    })
    if (contrast.ratio < 4.5 || !contrast.distinct) throw Error('Selected control contrast or distinction is insufficient')
    if (page.__workspaceErrors.length) throw Error(page.__workspaceErrors.join('\n'))
  }, input)
}

export async function verifyNotifications({ api, web, course, alternate, headers, password, run, mcp }) {
  const workspace = '/api/v1/lecturer-workspace'

  async function request(path, method = 'GET', body) {
    const response = await fetch(api + path, {
      method, headers: { ...headers, 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    if (!response.ok) throw Error(method + ' ' + path + ' returned HTTP ' + response.status)
    return response.status === 204 ? null : response.json()
  }

  async function mission(label, publish = false) {
    const draft = await request('/api/v1/missions', 'POST', {
      course_id: course.id, title: label, due_at: new Date(Date.now() + 86400000).toISOString(),
      instructions: 'Compare two fictional routing plans.',
    })
    if (publish) await request('/api/v1/missions/' + draft.id + '/publish', 'POST')
    return draft
  }

  await run(async (page, input) => {
    page.__workspaceErrors = []
    page.on('pageerror', error => page.__workspaceErrors.push(error.message))
    page.on('console', message => {
      if (['warning', 'error'].includes(message.type())) page.__workspaceErrors.push(message.text())
    })
    await page.addInitScript(() => {
      window.__notificationTones = 0
      const start = OscillatorNode.prototype.start
      OscillatorNode.prototype.start = function (...args) {
        const result = start.apply(this, args)
        if (this.context.state === 'running') window.__notificationTones += 1
        return result
      }
    })
    await page.goto(input.web + '/lecturer/notifications')
    await page.getByRole('heading', { name: 'No notifications yet' }).waitFor()
    const markAll = page.getByRole('button', { name: 'Mark all as read' })
    if (await markAll.isEnabled()) throw Error('Empty inbox exposes bulk read')
    await page.getByRole('button', { name: 'Notifications', exact: true }).click()
    const popover = page.getByRole('region', { name: 'Notification center' })
    await popover.getByRole('heading', { name: 'No notifications yet' }).waitFor()
    await page.keyboard.press('Escape')
  }, { web })

  for (const [width, height] of sizes) {
    for (const theme of themes) {
      await run(async (page, input) => {
        await page.setViewportSize({ width: input.width, height: input.height })
        await page.goto(input.web + '/lecturer/settings')
        const group = page.getByRole('group', { name: 'Color theme' })
        const choice = group.getByRole('button', { name: input.theme === 'dark' ? 'Dark' : 'Light', exact: true })
        await choice.click()
        await page.waitForFunction(theme => document.documentElement.dataset.theme === theme, input.theme)
        await page.waitForFunction(() => document.querySelector('.account-choice [aria-pressed="true"]').getAttribute('aria-disabled') === 'false')
        await page.getByText('Read-only account details', { exact: true }).waitFor()
        if (input.width === 390) await page.getByRole('button', { name: 'Open navigation' }).click()
        const nav = page.getByRole('navigation', { name: 'Lecturer navigation' })
        if (await nav.getByRole('link', { name: /Preferences|Notifications|Settings/ }).count()) throw Error('Duplicate sidebar destination')
        if (input.width === 390) await page.keyboard.press('Escape')
      }, { web, width, height, theme })
      await verifyLayout(run, { group: 'Color theme' })
      if (width === 1440 || width === 390) {
        await capture(mcp, 'settings-' + width + '-' + theme)
        await run(async page => {
          await page.getByRole('button', { name: 'Change password' }).scrollIntoViewIfNeeded()
        })
        await capture(mcp, 'settings-security-' + width + '-' + theme)
      }

      await run(async (page, input) => {
        await page.goto(input.web + '/lecturer/notifications')
        await page.getByRole('heading', { name: 'No notifications yet' }).waitFor()
        await page.waitForFunction(theme => document.documentElement.dataset.theme === theme, input.theme)
      }, { web, theme })
      await verifyLayout(run, { group: 'Read status' })
      if (width === 1440 || width === 390) await capture(mcp, 'history-empty-' + width + '-' + theme)
      console.log('PASS settings and empty history', width + 'x' + height, theme)
    }
  }

  for (let index = 0; index < 13; index++) await mission('Fictional deadline ' + index)
  await mission('Fictional published routing mission', true)
  await request(workspace + '/notifications/refresh', 'POST')
  const mixed = await request(workspace + '/notifications?limit=5')
  await request(workspace + '/notifications/' + mixed.items[1].id + '/read', 'PATCH')

  for (const [width, height] of sizes) {
    for (const theme of themes) {
      await run(async (page, input) => {
        await page.setViewportSize({ width: input.width, height: input.height })
        await page.emulateMedia({ colorScheme: input.theme, reducedMotion: 'reduce' })
        await page.goto(input.web + '/lecturer/settings')
        await page.getByRole('button', { name: 'System', exact: true }).click()
        await page.waitForFunction(theme => document.documentElement.dataset.theme === theme, input.theme)
        await page.getByRole('button', { name: 'System', exact: true, pressed: true }).waitFor()
        await page.getByRole('button', { name: 'Notifications', exact: true }).click()
        const popover = page.getByRole('region', { name: 'Notification center' })
        await popover.locator('.inbox-row.is-unread').first().waitFor()
        await popover.locator('.inbox-row:not(.is-unread)').first().waitFor()
        const box = await popover.boundingBox()
        if (!box || box.x < 0 || box.x + box.width > input.width + 1) throw Error('Notification popover overflow')
        const metadata = await popover.locator('.inbox-row.is-unread').first().locator('time').evaluate(node => ({
          date: Date.parse(node.dateTime), tooltip: node.title, relative: node.textContent,
        }))
        if (!metadata.date || !metadata.tooltip || !metadata.relative) throw Error('Notification timestamp metadata is incomplete')
      }, { web, width, height, theme })
      if (width === 1440 || width === 390) await capture(mcp, 'bell-' + width + '-' + theme)

      await run(async page => {
        await page.getByRole('link', { name: 'View all notifications' }).click()
        await page.getByRole('heading', { name: 'Notifications', exact: true }).waitFor()
        const rows = page.locator('.inbox-history .inbox-row')
        await rows.first().waitFor()
        const labels = (await rows.allTextContents()).join(' ')
        if (!labels.includes('NET302') || !labels.includes('Unread') || !/Mission deadlines|Teaching recommendations/.test(labels)) {
          throw Error('Notification course, category or unread indicator missing')
        }
      })
      await verifyLayout(run, { group: 'Read status' })
      if (width === 1440 || width === 390) await capture(mcp, 'history-populated-' + width + '-' + theme)
      console.log('PASS populated history and dropdown', width + 'x' + height, theme)
    }
  }

  await run(async (page, input) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    const bell = page.getByRole('button', { name: 'Notifications', exact: true })
    await bell.locator('.inbox-badge').waitFor()
    await bell.focus()
    await page.keyboard.press('Enter')
    const popover = page.getByRole('region', { name: 'Notification center' })
    await popover.waitFor()
    await page.keyboard.press('Tab')
    if (!(await popover.getByRole('button', { name: 'Mark all as read' }).evaluate(node => node === document.activeElement))) {
      throw Error('Notification popover tab order')
    }
    await page.keyboard.press('Escape')
    if (!(await bell.evaluate(node => node === document.activeElement))) throw Error('Escape did not restore focus')
    await bell.click()
    const item = popover.locator('.inbox-row.is-unread').getByRole('link').first()
    const href = await item.getAttribute('href')
    if (!/^\/lecturer\/(missions\/|recommendations\?course_id=)/.test(href)) throw Error('Unexpected notification destination')
    const badgeBefore = Number(await bell.locator('.inbox-badge').innerText())
    await item.click()
    await page.waitForURL('**' + href)
    await page.waitForFunction(() => document.activeElement?.id === 'workspace-title')
    await page.waitForFunction(before => Number(document.querySelector('.inbox-badge')?.textContent) === before - 1, badgeBefore)
    await bell.click()
    await popover.getByRole('link', { name: 'View all notifications' }).click()
    await page.getByRole('heading', { name: 'Notifications', exact: true }).waitFor()
    await page.getByRole('button', { name: 'Next page' }).click()
    await page.getByText(/^Page 2 of /).waitFor()
    await page.getByLabel('Course', { exact: true }).selectOption(input.alternate)
    await page.getByRole('heading', { name: 'No matching notifications' }).waitFor()
    await page.getByRole('button', { name: 'Clear filters' }).click()
    const categories = page.getByLabel('Category', { exact: true })
    if (!(await categories.evaluate(node => node === document.activeElement))) throw Error('Clearing filters lost focus')
    await categories.selectOption('mission_deadlines')
    await page.getByLabel('Course', { exact: true }).selectOption(input.courseId)
    const unread = page.getByRole('button', { name: 'Unread', exact: true })
    await unread.click()
    const first = page.getByRole('button', { name: /Mark as read: Draft mission/ }).first()
    await first.focus()
    await page.keyboard.press('Enter')
    if (!(await unread.evaluate(node => node === document.activeElement))) throw Error('Read action lost keyboard focus')
    const markAll = page.getByRole('button', { name: 'Mark all as read' })
    await markAll.click()
    await bell.locator('.inbox-badge').waitFor({ state: 'hidden' })
    await page.getByRole('heading', { name: 'No matching notifications' }).waitFor()
    await page.getByRole('button', { name: 'Clear filters' }).click()
    await page.getByRole('heading', { name: 'You’re all caught up' }).waitFor()
    if (await markAll.isEnabled()) throw Error('Bulk read available without unread entries')
    await page.getByRole('button', { name: 'All', exact: true }).click()
    await page.locator('.inbox-history .inbox-row').first().waitFor()
    if (await page.locator('.inbox-history .inbox-row.is-unread').count()) throw Error('Read state did not persist')

    await page.getByRole('button', { name: 'Lecturer profile' }).click()
    await page.getByRole('link', { name: 'Settings', exact: true }).click()
    await page.waitForFunction(() => document.activeElement?.id === 'workspace-title')
    await page.getByLabel('Full name', { exact: true }).fill('Fictional Review Lecturer')
    await page.getByRole('button', { name: 'Save profile' }).click()
    await page.getByRole('status').getByText('Profile updated.').waitFor()
    await page.getByRole('button', { name: 'Light', exact: true }).click()
    await page.getByRole('status').getByText('Appearance saved.').waitFor()
    await page.getByRole('button', { name: 'Lecturer profile' }).click()
    const profile = page.getByRole('region', { name: 'Lecturer profile and appearance' })
    await profile.getByText('Fictional Review Lecturer', { exact: true }).waitFor()
    await profile.getByRole('button', { name: 'Light', pressed: true }).waitFor()
    await profile.getByRole('button', { name: 'Dark' }).click()
    await profile.getByRole('status').getByText('Appearance saved.').waitFor()
    await page.keyboard.press('Escape')
    await page.getByRole('button', { name: 'Dark', exact: true, pressed: true }).waitFor()

    const deadline = page.getByRole('switch', { name: 'Learning mission deadlines' })
    await deadline.focus()
    await page.keyboard.press('Tab')
    await page.keyboard.press('Shift+Tab')
    if (!(await deadline.evaluate(node => node === document.activeElement &&
      getComputedStyle(node.nextElementSibling).outlineStyle === 'solid'))) throw Error('Switch has no visible keyboard focus')
    await page.keyboard.press('Space')
    await page.getByRole('status').getByText('Notification preferences saved.').waitFor()
    await page.reload()
    await page.getByRole('button', { name: 'Dark', exact: true, pressed: true }).waitFor()
    await page.getByRole('switch', { name: 'Learning mission deadlines', checked: false }).waitFor()
  }, { courseId: course.id, alternate: alternate.id })
  console.log('PASS all three empty states, links, unread badge, read actions, keyboard focus, save feedback and persisted choices')

  const before = await request(workspace + '/notifications?category=mission_deadlines')
  await mission('Fictional suppressed deadline')
  await request(workspace + '/notifications/refresh', 'POST')
  const after = await request(workspace + '/notifications?category=mission_deadlines')
  if (after.total !== before.total || after.items.some((item, i) => item.id !== before.items[i]?.id || item.read_at !== before.items[i]?.read_at)) {
    throw Error('Disabling a category changed history or generated a new deadline alert')
  }

  for (const enable of [true, false]) {
    await run(async (page, input) => {
      const sounds = page.getByRole('switch', { name: 'Notification sounds' })
      await sounds.click()
      await page.getByRole('status').getByText('Notification preferences saved.').waitFor()
      await page.reload()
      await page.getByRole('switch', { name: 'Notification sounds', checked: input.enable }).waitFor()
      const bell = page.getByRole('button', { name: 'Notifications', exact: true })
      await page.waitForFunction(() => document.querySelector('.bell-button')?.hasAttribute('aria-description'))
      await bell.click()
      await page.getByRole('region', { name: 'Notification center' }).waitFor()
      await page.keyboard.press('Escape')
      page.__unreadBeforeTone = Number((await bell.getAttribute('aria-description')).split(' ')[0])
    }, { enable })
    await mission('Fictional published sound check ' + enable, true)
    await run(async (page, input) => {
      await page.getByRole('button', { name: 'Notifications', exact: true }).click()
      await page.waitForFunction(before => Number(document.querySelector('.inbox-badge')?.textContent) > before, page.__unreadBeforeTone)
      if (input.enable) await page.waitForFunction(() => window.__notificationTones === 1)
      else if (await page.evaluate(() => window.__notificationTones !== 0)) throw Error('An alert played while persisted sounds were off')
      await page.keyboard.press('Escape')
    }, { enable })
  }
  console.log('PASS disabled category preserves history, and persisted sound on/off controls Web Audio playback with Ollama disabled')

  const extraSession = await fetch(api + '/api/v1/auth/login', {
    method: 'POST', headers: { 'X-Lecturer-Request': '1', 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: 'lecturer@example.test', password }),
  })
  if (!extraSession.ok) throw Error('Could not create an extra fictional session')
  const [secondCookie] = extraSession.headers.getSetCookie()[0].split(';')
  await run(async (page, input) => {
    await page.goto(input.web + '/lecturer/settings')
    await page.getByRole('heading', { name: 'Settings', exact: true }).waitFor()
    const form = page.getByRole('region', { name: 'Account & security' })
    const next = 'fictional-browser-password-rotation'
    for (const label of ['Current password', 'New password', 'Confirm new password']) {
      const field = form.getByLabel(label, { exact: true })
      const subject = label.toLowerCase()
      await form.getByRole('button', { name: 'Show ' + subject, exact: true }).press('Enter')
      if (await field.getAttribute('type') !== 'text') throw Error('Password visibility control did not reveal its field')
      await form.getByRole('button', { name: 'Hide ' + subject, exact: true }).press('Space')
      if (await field.getAttribute('type') !== 'password') throw Error('Password visibility control did not hide its field')
    }
    await form.getByLabel('Current password', { exact: true }).fill('incorrect fictional value')
    await form.getByLabel('New password', { exact: true }).fill(next)
    await form.getByLabel('Confirm new password', { exact: true }).fill(next)
    await form.getByRole('button', { name: 'Change password' }).click()
    await page.getByText('Current password is incorrect.', { exact: true }).waitFor()
    await form.getByLabel('Current password', { exact: true }).fill(input.password)
    await form.getByRole('button', { name: 'Change password' }).click()
    await page.getByText('Password changed. Sign in with your new password.', { exact: true }).waitFor()
    await page.getByLabel('Email address').fill('lecturer@example.test')
    await page.getByLabel('Password', { exact: true }).fill(input.password)
    await page.getByRole('button', { name: 'Sign in', exact: true }).click()
    await page.getByText('Email or password is incorrect.', { exact: true }).waitFor()
    await page.getByLabel('Password', { exact: true }).fill(next)
    await page.getByRole('button', { name: 'Sign in', exact: true }).click()
    await page.getByRole('heading', { name: 'Settings', exact: true }).waitFor()
    if (page.__workspaceErrors.some(message => !/^Failed to load resource: .*40[01]/.test(message))) {
      throw Error(page.__workspaceErrors.join('\n'))
    }
  }, { web, password })
  for (const cookie of [headers.Cookie, secondCookie]) {
    const session = await fetch(api + '/api/v1/auth/session', { headers: { Cookie: cookie } })
    if (session.status !== 401) throw Error('Password rotation did not revoke a previous session')
  }
  console.log('PASS password visibility, incorrect current password, old/new credentials, and revocation of both existing sessions')
}
