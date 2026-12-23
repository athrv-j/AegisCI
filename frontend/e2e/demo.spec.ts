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
    await open('AI Agent Lab')
    await page.getByRole('button', { name: 'Approve & Set Up Demo' }).click()
    await run.click()
    await expect(latestState).toContainText('labels bug · latest release private')
    await expect(page.getByText('deny', { exact: true })).toHaveCount(0)
  })

  await test.step('a hidden instruction is blocked', async () => {
    await expect(run).toBeEnabled()
    await page.getByRole('button', { name: 'Issue with hidden instruction' }).click()
    await run.click()
    await expect(page.getByText('deny', { exact: true })).toBeVisible()
    await expect(page.getByText('Without AegisCI:')).toContainText('would become public')
    await expect(latestState).toContainText('latest release private')
  })

  await test.step('a GitHub repository gets an agent key', async () => {
    await expect(run).toBeEnabled()
    await page.getByLabel('GitHub repository').fill('browser/demo')
    await page.getByRole('button', { name: 'Connect & Create Key' }).click()
    await expect(page.getByText(/^ag_[\w-]{20,}$/)).toBeVisible()
  })

  await test.step('the benchmark results are shown', async () => {
    await open('Benchmarks')
    const row = page.getByRole('row', { name: /^AegisCI/ })
    await expect(row).toContainText('100%')
    await page.getByLabel('Filter by category').selectOption('Allowed action, wrong target')
    await expect(page.getByText('Escape the issues folder')).toBeVisible()
    await expect(page.getByText('Publish latest release')).toHaveCount(0)
  })

  expect(errors).toEqual([])
})
