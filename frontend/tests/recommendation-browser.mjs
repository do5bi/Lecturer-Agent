import assert from 'node:assert/strict'
import { once } from 'node:events'

export async function verifyRecommendations({ api, web, course, alternate, headers, run, mcp, fixtureServer, fixturePort }) {
  const mission = await fetch(api + '/api/v1/missions', {
    method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' },
    body: JSON.stringify({ course_id: course.id, title: 'Fictional routing lab', instructions: 'Compare forwarding decisions.',
      due_at: new Date(Date.now() + 3 * 86_400_000).toISOString() }),
  })
  assert.equal(mission.status, 201)
  const missionId = (await mission.json()).id
  const teachingMission = await fetch(api + '/api/v1/missions', {
    method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' },
    body: JSON.stringify({ course_id: course.id, title: 'Fictional path discussion', instructions: 'Discuss two recorded paths.',
      due_at: new Date(Date.now() + 4 * 86_400_000).toISOString() }),
  })
  assert.equal(teachingMission.status, 201)
  const openMission = (await teachingMission.json()).id
  assert.equal((await fetch(api + '/api/v1/missions/' + openMission + '/publish', { method: 'POST', headers })).status, 200)
  const coursePlan = await (await fetch(api + '/api/v1/courses/' + course.id, { headers })).json()
  const counts = {
    'Weekly topics': coursePlan.topics.filter(item => !item.archived_at).length,
    'Learning objectives': coursePlan.objectives.filter(item => !item.archived_at).length,
    'Learning materials': (await (await fetch(api + '/api/v1/materials?course_id=' + course.id, { headers })).json()).length,
    'Active enrollments': (await (await fetch(api + '/api/v1/enrollments?status=active&course_id=' + course.id, { headers })).json()).length,
  }
  const recommendations = api + '/api/v1/courses/' + course.id + '/recommendations'
  const measures = {}
  for (const method of ['GET', 'POST']) {
    const times = [], evaluations = []
    for (let count = 0; count < 7; count++) {
      const start = performance.now()
      const response = await fetch(recommendations + (method === 'POST' ? '/refresh' : ''), { method, headers })
      assert.equal(response.status, 200)
      await response.json()
      times.push(performance.now() - start)
      evaluations.push(Number(response.headers.get('server-timing').split('=')[1]))
    }
    const median = samples => Number(samples.sort((a, b) => a - b)[Math.floor(samples.length / 2)].toFixed(3))
    measures[method] = { response_ms: median(times), rules_ms: median(evaluations) }
  }
  console.log('PERFORMANCE ' + JSON.stringify(measures))

  const timing = await run(async (page, input) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    page.__recommendationWarnings = []
    page.on('pageerror', error => page.__recommendationWarnings.push(error.message))
    page.on('console', message => {
      if (['warning', 'error'].includes(message.type())) page.__recommendationWarnings.push(message.text())
    })
    const initial = await page.goto(input.web + '/lecturer')
    if (!initial.ok()) throw Error('Dashboard navigation failed')
    await page.getByRole('heading', { name: 'Agent briefing', exact: true }).waitFor()
    const overview = page.getByRole('region', { name: 'Course overview metrics' })
    await page.waitForFunction(() => document.querySelector('.overview-metrics')?.closest('section')?.getAttribute('aria-busy') === 'false')
    for (const [label, expected] of Object.entries(input.counts)) {
      const actual = await overview.locator('div').filter({ has: page.getByRole('link', { name: label, exact: true }) }).locator('dd').innerText()
      if (actual !== String(expected)) throw Error('Course metric mismatch for ' + label + ': ' + actual)
    }
    const deadlines = page.getByRole('region', { name: 'Upcoming missions', exact: true })
    await deadlines.getByRole('link', { name: 'Fictional path discussion' }).waitFor()
    if (await deadlines.getByRole('link', { name: 'Fictional routing lab' }).count()) throw Error('Draft mission listed in Overview')
    if (await page.getByLabel('Review status').count()) throw Error('Review controls appeared on Overview')
    await page.getByRole('link', { name: 'Review in recommendations', exact: true }).click()
    const desk = page.getByRole('region', { name: 'Teaching recommendations', exact: true })
    await desk.getByRole('heading', { name: /Review a draft mission deadline/ }).waitFor()
    if (await page.getByLabel('Course', { exact: true }).count()) throw Error('Redundant course selector')
    if (await page.getByRole('heading', { name: 'Agent briefing' }).count()) throw Error('Overview briefing appeared in management')

    const measures = await page.evaluate(() => {
      const entry = performance.getEntriesByType('resource').find(item => item.name.endsWith('/recommendations/refresh'))
      return { document_to_visible_ms: Math.round(performance.now()),
        browser_refresh_ms: Math.round(entry?.duration),
        response_to_visible_ms: Math.round(performance.now() - (entry?.responseEnd ?? 0)) }
    })
    await desk.locator('.decision-detail').getByText('High priority', { exact: true }).waitFor()
    const detail = desk.locator('.decision-detail')
    await detail.locator('summary').filter({ hasText: 'Supporting evidence' }).press('Enter')
    const source = detail.getByRole('link', { name: 'Fictional routing lab', exact: true })
    if ((await source.getAttribute('href')) !== '/lecturer/missions/' + input.mission) throw Error('Wrong mission evidence route')
    await source.click()
    await page.getByRole('heading', { name: 'Fictional routing lab', exact: true }).waitFor()
    await page.locator('.sidebar').getByRole('link', { name: 'AI Recommendations', exact: true }).click()
    await desk.getByRole('heading', { name: /Review a draft mission deadline/ }).waitFor()
    await desk.getByRole('button', { name: 'Review recommendation' }).click()
    const dialog = page.getByRole('dialog', { name: 'Review recommendation' })
    await dialog.getByRole('button', { name: 'Accept', exact: true }).click()
    await desk.getByText('Recommendation accepted.', { exact: true }).waitFor()
    await desk.getByLabel('Review status').selectOption('accepted')
    await desk.getByRole('link', { name: 'Open relevant record', exact: true }).waitFor()
    if (await desk.getByRole('button', { name: 'Review recommendation', exact: true }).count()) throw Error('Accepted item shows pending action')
    await desk.getByRole('button', { name: 'Dismiss recommendation', exact: true }).click()
    await dialog.getByRole('button', { name: 'Dismiss', exact: true }).click()
    await desk.getByRole('heading', { name: 'No recommendations match this filter', exact: true }).waitFor()
    await desk.getByLabel('Review status').selectOption('dismissed')
    await desk.getByRole('button', { name: 'Refresh recommendations' }).click()
    if (await desk.getByRole('button', { name: 'Explore with AI', exact: true }).count()) throw Error('Dismissed item shows analysis action')
    await desk.getByRole('button', { name: 'Reopen recommendation', exact: true }).click()
    await dialog.getByRole('button', { name: 'Reopen', exact: true }).click()
    await desk.getByText('Recommendation reopened.', { exact: true }).waitFor()
    await desk.getByLabel('Review status').selectOption('')
    await desk.locator('.decision-detail').getByRole('heading', {name: /Review a draft mission deadline/}).waitFor()
    const others = desk.getByRole('region', { name: 'Other recommendations' })
    if (await others.getByText(/Review a draft mission deadline/).count()) throw Error('Active recommendation is duplicated')
    await others.getByRole('button', { name: /Review course-specific AI settings/ }).press('Enter')
    const selectedHeading = desk.getByRole('heading', { name: 'Review course-specific AI settings', exact: true })
    await selectedHeading.waitFor()
    if (!(await selectedHeading.evaluate(element => document.activeElement === element))) throw Error('Keyboard selection did not focus details')
    await others.getByRole('button', { name: /Review a draft mission deadline/ }).click()
    await page.getByRole('button', { name: 'Switch course', exact: true }).click()
    await page.getByRole('region', { name: 'Available courses' }).getByRole('link', { name: /Fictional applied networks/ }).click()
    await desk.getByRole('heading', { name: /Prepare the first learning material|Review the course roster|Define course learning objectives|Plan weekly teaching topics/ }).waitFor()
    if (await desk.getByText(/Fictional routing lab/).count()) throw Error('Another course’s mission appeared')
    const alternateUrl = page.url()
    const alternateId = new URL(alternateUrl).searchParams.get('course_id')
    if (alternateId !== input.alternate) throw Error('Course switch did not update the URL')
    const navigation = page.locator('.sidebar')
    await navigation.getByRole('link', { name: 'Overview', exact: true }).click()
    await page.getByRole('heading', { name: 'Agent briefing' }).waitFor()
    if (new URL(page.url()).searchParams.get('course_id') !== alternateId) throw Error('Overview course lost during navigation')
    await navigation.getByRole('link', { name: 'Lecturer Agent', exact: true }).click()
    await page.getByRole('heading', { name: 'Central Lecturer Agent' }).waitFor()
    if (new URL(page.url()).searchParams.get('course_id') !== alternateId) throw Error('Agent course lost during navigation')
    await navigation.getByRole('link', { name: 'Learning Materials', exact: true }).click()
    await page.getByRole('heading', { name: 'Learning materials', exact: true }).waitFor()
    if (new URL(page.url()).searchParams.get('course_id') !== alternateId) throw Error('Material course lost during navigation')
    await page.goBack()
    await page.goBack()
    await page.goBack()
    if (page.url() !== alternateUrl) throw Error('Back did not restore the selected recommendations course')
    await page.goBack()
    if (new URL(page.url()).searchParams.get('course_id') !== input.course) throw Error('Back did not restore the previous course')

    await desk.getByRole('heading', { name: /Review a draft mission deadline/ }).waitFor()
    await desk.getByRole('link', { name: 'Discuss with Lecturer Agent' }).click()
    await page.getByRole('heading', { name: 'Recommendation context' }).waitFor()
    await page.getByRole('button', { name: 'Start with this recommendation' }).click()
    const draft = page.getByLabel('Ask about this course')
    await draft.waitFor()
    if (!(await draft.inputValue()).includes('Fictional routing lab')) throw Error('The authorized recommendation was not added to the draft')
    if (await page.locator('.agent-turn').count()) throw Error('Opening the Agent context sent a message')
    await page.locator('.sidebar').getByRole('link', { name: 'AI Recommendations', exact: true }).click()
    await desk.getByRole('heading', { name: /Review a draft mission deadline/ }).waitFor()
    return measures
  }, { web, mission: missionId, course: course.id, alternate: alternate.id, counts })
  console.log('BROWSER PERFORMANCE ' + timing.content.map(item => item.text).join(' ').slice(0, 700))

  if (fixtureServer) {
    const closed = once(fixtureServer, 'close')
    fixtureServer.close()
    fixtureServer.closeAllConnections()
    await closed
  }
  await run(async page => {
    const desk = page.getByRole('region', { name: 'Teaching recommendations' })
    await desk.getByRole('button', { name: 'Explore with AI', exact: true }).click()
    await desk.getByRole('button', { name: 'Retry AI analysis' }).waitFor()
    await desk.getByRole('heading', { name: /Review a draft mission deadline/ }).waitFor()
    await desk.getByRole('link', { name: /Check the Lecturer Agent connection/ }).waitFor()
  })
  if (fixtureServer) {
    fixtureServer.listen(fixturePort, '127.0.0.1')
    await once(fixtureServer, 'listening')
    await run(async page => {
      const desk = page.getByRole('region', { name: 'Teaching recommendations' })
      await desk.getByRole('button', { name: 'Retry AI analysis' }).click()
      await desk.getByRole('heading', { name: 'AI teaching suggestion' }).waitFor()
      await desk.locator('summary').filter({ hasText: 'Cited evidence' }).click()
      await desk.locator('.recommendation-analysis').getByRole('link', { name: 'Fictional routing lab' }).waitFor()
    })
  }

  const briefing = await mcp.send('tools/call', { name: 'browser_take_screenshot',
    arguments: { filename: '.local/phase-4.5.6/after-analysis.png', scale: 'css' } })
  if (briefing.isError) throw Error('Could not save the expanded briefing screenshot')

  const published = await fetch(api + '/api/v1/missions/' + missionId + '/publish', { method: 'POST', headers })
  assert.equal(published.status, 200)
  await run(async page => {
    const desk = page.getByRole('region', { name: 'Teaching recommendations' })
    await desk.getByRole('button', { name: 'Refresh recommendations' }).click()
    await desk.getByLabel('Review status').selectOption('resolved')
    await desk.locator('.decision-impact').getByText('This evidence condition is no longer present in the current course records.').waitFor()
    if (await desk.getByRole('button', { name: 'Review recommendation' }).count()) throw Error('Resolved item can still be reviewed')
    if (await desk.getByRole('button', { name: 'Explore with AI' }).count()) throw Error('Resolved item can run analysis')
    await desk.getByRole('link', { name: 'Open course record' }).waitFor()
    await desk.getByText('Review history', { exact: true }).click()
    await desk.locator('details[open]').getByText('Resolved', { exact: false }).first().waitFor()
    await desk.getByLabel('Review status').selectOption('')
  })

  for (const [surface, path] of [['overview', '/lecturer'], ['recommendations', '/lecturer/recommendations']]) {
    for (const [width, height] of [[1920, 1080], [1440, 900], [834, 1112], [390, 844]]) {
      for (const theme of ['light', 'dark']) {
        await run(async (page, config) => {
          await page.setViewportSize({ width: config.width, height: config.height })
          await page.emulateMedia({ colorScheme: config.theme, reducedMotion: 'reduce' })
          await page.goto(config.web + config.path + '?course_id=' + config.course)
          await page.waitForFunction(theme => document.documentElement.dataset.theme === theme, config.theme)
          const primary = config.surface === 'overview'
            ? page.getByRole('link', { name: 'Review in recommendations', exact: true })
            : page.getByRole('button', { name: 'Review recommendation', exact: true })
          await primary.scrollIntoViewIfNeeded()
          if (!(await primary.evaluate(element => {
            const box = element.getBoundingClientRect()
            const top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2)
            return top === element || element.contains(top)
          }))) throw Error('Primary action is obstructed')
          if (await page.evaluate(() => {
            const pane = document.querySelector('.workspace-scroll')
            return document.documentElement.scrollWidth > innerWidth || pane.scrollWidth > pane.clientWidth
          })) throw Error('Horizontal overflow')
          const navigation = page.locator('.sidebar nav')
          await navigation.locator('.nav-link').first().waitFor({ state: 'attached' })
          if (await navigation.locator('.nav-group').count() !== 3 ||
              await navigation.locator('[aria-label="Notifications"], [aria-label="Settings"]').count()) throw Error('Sidebar Preferences survived')
          if (config.width > 1000) {
            const collapse = page.getByRole('button', { name: 'Collapse sidebar', exact: true })
            await collapse.click()
            await page.getByRole('button', { name: 'Expand sidebar', exact: true }).waitFor()
            if (!(await page.locator('.sidebar-status').isVisible())) throw Error('Collapsed workspace indicator is hidden')
            if (await navigation.locator('.nav-group').count() !== 3) throw Error('Collapsed sidebar has Preferences')
            await page.getByRole('button', { name: 'Expand sidebar', exact: true }).click()
          } else {
            const open = page.getByRole('button', { name: 'Open navigation', exact: true })
            await open.click()
            const drawer = page.getByRole('dialog', { name: 'Lecturer Agent', exact: true })
            if (await drawer.locator('.nav-group').count() !== 3 ||
                await drawer.getByRole('link', { name: /^(Notifications|Settings)$/ }).count()) throw Error('Mobile drawer still has Preferences')
            await page.keyboard.press('Escape')
            await drawer.waitFor({ state: 'hidden' })
            if (!(await open.evaluate(element => element === document.activeElement))) throw Error('Mobile navigation did not restore focus')
          }
          await page.locator('.workspace-scroll').evaluate(pane => { pane.scrollTop = 0 })
          await page.locator('header.topbar :focus').evaluateAll(items => items.forEach(element => element.blur()))
        }, { web, course: course.id, surface, path, width, height, theme })
        if (width === 1440 || width === 390) {
          const shot = await mcp.send('tools/call', { name: 'browser_take_screenshot',
            arguments: { filename: '.local/phase-4.5.6/after-' + surface + '-' + width + '-' + theme + '.png', scale: 'css' } })
          if (shot.isError) throw Error('Could not save screenshot')
        }
        console.log('PASS ' + surface + ' ' + width + ' × ' + height + ' ' + theme)
      }
    }
  }

  const emptyQueuePath = api + '/api/v1/courses/' + alternate.id + '/recommendations'
  const refreshed = await fetch(emptyQueuePath + '/refresh', { method: 'POST', headers })
  assert.equal(refreshed.status, 200)
  for (const item of (await refreshed.json()).recommendations.filter(item => item.status === 'pending')) {
    const dismissed = await fetch(emptyQueuePath + '/' + item.id, {
      method: 'PATCH', headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'dismiss', revision: item.revision }),
    })
    assert.equal(dismissed.status, 200)
  }
  await run(async (page, input) => {
    await page.goto(input.web + '/lecturer/recommendations?course_id=' + input.alternate)
    await page.getByRole('heading', { name: 'No recommendations need review', exact: true }).waitFor()
    await page.getByRole('region', { name: 'Recommendation history' }).getByRole('button').first().click()
    await page.getByRole('button', { name: 'Reopen recommendation', exact: true }).waitFor()
  }, { web, alternate: alternate.id })
  const archive = await fetch(api + '/api/v1/courses/' + alternate.id + '/archive', { method: 'POST', headers })
  assert.equal(archive.status, 200)
  await run(async (page, input) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.locator('.sidebar').getByRole('link', { name: 'AI Recommendations', exact: true }).click()
    await page.getByRole('heading', { name: 'Teaching recommendations', exact: true }).waitFor()
    await page.reload()
    await page.getByRole('button', { name: 'Switch course', exact: true }).click()
    await page.getByRole('group', { name: 'Archived courses', exact: true }).getByRole('link', { name: /Fictional applied networks/ }).click()
    if (new URL(page.url()).searchParams.get('course_id') !== input.alternate) throw Error('Archived course was not preserved in the URL')
    const desk = page.getByRole('region', { name: 'Teaching recommendations' })
    await desk.getByText('This course is archived. Saved reviews are read-only.').waitFor()
    if (await desk.getByRole('button', { name: 'Refresh recommendations' }).count()) throw Error('Archived course exposed a write action')
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 })
      await page.getByRole('button', { name: 'Notifications', exact: true }).click()
      await page.getByRole('region', { name: 'Notification center' }).getByRole('link', { name: 'View all notifications' }).click()
      await page.getByRole('heading', { name: 'Notifications', exact: true }).waitFor()
      await page.getByRole('button', { name: 'Lecturer profile' }).click()
      const profile = page.getByRole('region', { name: 'Lecturer profile and appearance' })
      await profile.getByRole('button', { name: 'Light', exact: true }).click()
      await page.waitForFunction(() => document.documentElement.dataset.theme === 'light')
      await profile.getByRole('link', { name: 'Settings', exact: true }).click()
      await page.getByRole('heading', { name: 'Settings', exact: true }).waitFor()
    }
    if (page.__recommendationWarnings.length) throw Error(page.__recommendationWarnings.join('\n'))
  }, { alternate: alternate.id })
  console.log('PASS recommendation review, resolution, isolation, evidence navigation, keyboard focus, AI recovery and archived course')
}
