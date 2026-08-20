import { expect, test, type Page, type Route } from '@playwright/test'

import { replayDataset, replayReview, replayRun } from '../../src/api/replaySeed'

function envelope(data: unknown, msg = 'success'): string {
  return JSON.stringify({ code: 200, status: true, msg, data })
}

async function mockApi(page: Page): Promise<void> {
  await page.route('**/api/v1/**', async (route: Route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    const method = route.request().method()
    const json = (data: unknown) => route.fulfill({ status: 200, contentType: 'application/json', body: envelope(data) })

    if (path === '/api/v1/datasets' && method === 'GET') {
      await json({ pageNo: 1, pageSize: 100, total: 1, list: [replayDataset] })
    } else if (path === '/api/v1/demo' && method === 'POST') {
      await json(replayRun)
    } else if (path === `/api/v1/runs/${replayRun.id}` && method === 'GET') {
      await json(replayRun)
    } else if (path === `/api/v1/reviews/${replayReview.id}` && method === 'GET') {
      await json(replayReview)
    } else if (path === `/api/v1/reviews/${replayReview.id}/submit` && method === 'POST') {
      const payload = route.request().postDataJSON() as { decisions: unknown[] }
      expect(payload.decisions).toHaveLength(3)
      await json({ run_id: replayRun.id, accepted: 3, resumed: true })
    } else if (path === '/api/v1/candidates/preflight' && method === 'POST') {
      const candidate = (route.request().postDataJSON() as { candidate: { adapter: string; model: string } }).candidate
      await json({ valid: true, adapter: candidate.adapter, model: candidate.model, api_key_configured: true, structured_output_mode: 'native_preferred', unsupported_schema_keywords: [], warnings: [] })
    } else {
      await route.fulfill({ status: 404, contentType: 'application/json', body: JSON.stringify({ code: 404, status: false, msg: `No mock for ${method} ${path}`, data: null }) })
    }
  })
}

test.beforeEach(async ({ page }) => mockApi(page))

test('Replay demo opens the decision workbench and failure inspector', async ({ page }) => {
  await page.goto('/')
  await page.getByTestId('start-demo').click()

  await expect(page).toHaveURL(new RegExp(`/runs/${replayRun.id}$`))
  await expect(page.getByTestId('recommendation')).toContainText('vision-flash')
  await expect(page.locator('canvas')).toBeVisible()
  await page.getByRole('button', { name: 'Graph' }).click()
  await expect(page.getByTestId('graph-view')).toContainText('LangGraph execution')
  await page.getByRole('button', { name: /Failures/ }).click()
  await expect(page.getByText('case_000023').first()).toBeVisible()
})

test('four-step experiment flow reaches the real protocol preflight', async ({ page }) => {
  await page.goto('/experiments/new')
  await page.getByTestId('dataset-select').selectOption(replayDataset.id)
  await page.getByTestId('wizard-next').click()
  await expect(page.getByTestId('wizard-step-candidates')).toBeVisible()
  await page.getByTestId('wizard-next').click()
  await expect(page.getByTestId('wizard-step-protocol')).toBeVisible()
  await expect(page.getByText('Candidate concurrency')).toBeVisible()
})

test('blind review submits every case using winner option IDs', async ({ page }) => {
  await page.goto(`/reviews/${replayReview.id}?run=${replayRun.id}`)
  for (let index = 0; index < 3; index += 1) {
    await page.getByTestId('prefer-b').click()
    if (index < 2) await page.getByRole('button', { name: /Save & next/ }).click()
  }
  await expect(page.getByTestId('submit-review')).toBeEnabled()
  await page.getByTestId('submit-review').click()
  await expect(page).toHaveURL(new RegExp(`/runs/${replayRun.id}$`))
})
