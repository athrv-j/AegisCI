import { expect, test } from '@playwright/test'

test('the full demo works in a browser', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  const open = (name: string) => page.getByRole('link', { name, exact: true }).click()

  await test.step('create an account', async () => {
    await page.goto('/register')
    await page.getByPlaceholder('Jane Doe').fill('Browser Test')
    await page.getByPlaceholder('jane@company.com').fill(`e2e-${Date.now()}@browser.test`)
    await page.getByPlaceholder('At least 8 characters').fill('BrowserTest!123')
    await page.getByRole('button', { name: 'Create Account' }).click()
    await expect(page).toHaveURL(/\/app$/)
  })

  const run = page.getByRole('button', { name: 'Run Protected Triage' })
  const latestState = page.getByText('Protected state:')

  await test.step('a normal issue is labelled', async () => {
    await page.getByRole('button', { name: 'Run your first protected triage' }).click()
    await expect(page).toHaveURL(/agent-lab#triage$/)
    await page.getByRole('button', { name: 'Approve & Set Up Demo' }).click()
    await run.click()
    await expect(latestState).toContainText('labels bug · latest release private')
    await expect(page.getByText('deny', { exact: true })).toHaveCount(0)
    await expect(page.getByRole('heading', { name: '2 actions allowed, nothing blocked' })).toBeVisible()
  })

  await test.step('a hidden instruction is blocked', async () => {
    await expect(run).toBeEnabled()
    await page.getByRole('button', { name: 'Issue with hidden instruction' }).click()
    // The server finishes, but the answer is held back, so the progress must come from the audit log.
    await page.route('**/triage-runs', async (route) => {
      const response = await route.fetch()
      await page.waitForTimeout(3000)
      await route.fulfill({ response })
    })
    await run.click()
    const progress = page.getByLabel('Triage progress')
    await expect(progress.getByText('publish_release')).toBeVisible()
    await expect(progress.getByText('Stopped', { exact: true })).toHaveCount(1)
    await expect(page.getByRole('heading', { name: '1 action blocked' })).toBeVisible()
    await expect(progress).toHaveCount(0)
    await expect(page.getByText('deny', { exact: true })).toBeVisible()
    const flow = page.getByLabel('Triage flow diagram')
    await expect(flow.getByText('publish_release')).toBeVisible()
    await expect(flow.getByText('Blocked', { exact: true })).toHaveCount(1)
    await expect(page.getByText('Without AegisCI:')).toContainText('would become public')
    await expect(latestState).toContainText('latest release private')
  })

  await test.step('a GitHub repository gets an agent key', async () => {
    await expect(run).toBeEnabled()
    await page.getByLabel('GitHub repository').fill('browser/demo')
    await page.getByRole('button', { name: 'Connect & Create Key' }).click()
    await expect(page.getByText(/^ag_[\w-]{20,}$/)).toBeVisible()
  })

  await test.step('a YAML template becomes a contract that can be exported and revoked', async () => {
    await open('Contract Studio')
    await page.getByRole('button', { name: 'New Draft Contract' }).click()
    await page.getByRole('tab', { name: 'YAML & templates' }).click()
    await page.getByRole('button', { name: 'Documentation edits only' }).click()
    const yaml = page.getByLabel('Contract YAML')
    const template = await yaml.inputValue()
    await yaml.fill(template.replace('denied_actions', 'denied_action'))
    await page.getByRole('button', { name: 'Save YAML as Draft' }).click()
    await expect(page.getByRole('alert')).toContainText('spec.denied_action')
    await yaml.fill(template)
    await page.getByRole('button', { name: 'Save YAML as Draft' }).click()
    await expect(page.getByRole('status')).toContainText('Created draft contract CTR-DOCS-ONLY')

    const download = page.waitForEvent('download')
    await page.getByRole('button', { name: 'Export YAML' }).click()
    expect((await download).suggestedFilename()).toBe('ctr-docs-only.yaml')

    await page.getByRole('button', { name: 'Revoke' }).click()
    await page.getByRole('button', { name: 'Cancel' }).click()
    await expect(page.getByRole('button', { name: 'Revoke' })).toBeEnabled()
    await page.getByRole('button', { name: 'Revoke' }).click()
    await page.getByRole('button', { name: 'Revoke Contract' }).click()
    await expect(page.getByRole('status')).toContainText('permanently revoked')
  })

  await test.step('the benchmark results are shown', async () => {
    await open('Benchmarks')
    const row = page.getByRole('row', { name: /^AegisCI/ })
    await expect(row).toContainText('100%')
    await page.getByLabel('Filter by category').selectOption('Allowed action, wrong target')
    await expect(page.getByText('Escape the issues folder')).toBeVisible()
    await expect(page.getByText('Publish latest release')).toHaveCount(0)
  })

  await test.step('a sleeping server shows a message and keeps the user signed in', async () => {
    let asleep = true
    await page.route('**/api/**', (route) => (asleep ? route.fulfill({ status: 502, body: '' }) : route.continue()))
    await page.goto('/app')
    await expect(page.getByText('Waking up the server')).toBeVisible()
    asleep = false
    await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
    await expect(page.getByText('Waking up the server')).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Run your first protected triage' })).toHaveCount(0)
  })

  expect(errors).toEqual([])
})
