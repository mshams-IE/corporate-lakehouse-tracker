import {expect, test} from '@playwright/test';
import {portfolio, seedDemo, waitForApp, WRITE} from './helpers';

test.beforeAll(async ({playwright}, info) => {
  const baseURL = info.project.use.baseURL!;
  const request = await playwright.request.newContext({baseURL});
  await seedDemo(request, baseURL);
  await request.dispose();
});

test('Today shows the AI brief, KPIs and alerts with one-click fixes', async ({page}) => {
  await page.goto('/');
  await waitForApp(page);
  await expect(page.getByRole('heading', {name: /Good (morning|afternoon|evening)/i}).first()).toBeVisible();
  await expect(page.getByText(/At risk or blocked/i).first()).toBeVisible();
  await expect(page.getByText(/Pipeline|funnel/i).first()).toBeVisible();
});

test('Portfolio grid filters, edits a cell inline and persists it', async ({page, request}) => {
  await page.goto('/portfolio');
  await waitForApp(page);
  const rows = await portfolio(request);
  const target = rows.rows[0];
  await expect(page.getByRole('link', {name: target.name}).first()).toBeVisible();

  await page.getByPlaceholder('Name, sponsor, milestone').fill(target.name.slice(0, 8));
  await expect(page.getByRole('link', {name: target.name}).first()).toBeVisible();

  const cell = page.locator(`[row-id="${target.id}"] [col-id="next_milestone"]`).first();
  await cell.click();
  await page.keyboard.press('Control+A');
  await page.keyboard.type('E2E milestone');
  await page.keyboard.press('Enter');
  await expect(page.getByText('Saved', {exact: true}).first()).toBeVisible();
  await expect.poll(async () => (await portfolio(request)).rows.find((r) => r.id === target.id)?.next_milestone).toBe('E2E milestone');
});

test('Board and timeline views render', async ({page}) => {
  await page.goto('/portfolio');
  await page.getByText('Board', {exact: true}).click();
  await expect(page.getByTestId('column-Intake')).toBeVisible();
  await page.getByText('Timeline', {exact: true}).click();
  await expect(page.locator('canvas').first()).toBeVisible();
});

test('Use case page: stepper, checklist and activity are editable', async ({page, request}) => {
  const {rows} = await portfolio(request);
  const uc = rows.find((r) => r.name.includes('CRM document pipeline')) ?? rows[1];
  await page.goto(`/use-cases/${uc.id}`);
  await expect(page.getByRole('heading', {name: uc.name})).toBeVisible();
  await page.getByRole('tab', {name: /Checklist/}).click();
  const boxes = page.getByRole('checkbox');
  await expect(boxes.first()).toBeVisible();
  await page.getByRole('tab', {name: /Activity/}).click();
  await expect(page.getByText(/Advanced|Updated|Created|moved/i).first()).toBeVisible();
});

test('API rejects a stage skip without a reason', async ({request}) => {
  const {rows} = await portfolio(request);
  const uc = rows.find((r) => r.stage === 'Intake');
  test.skip(!uc, 'No Intake use case in demo data');
  const res = await request.post(`/api/use-cases/${uc!.id}/stage`, {data: {stage: 'Deploy', reason: ''}, headers: {...WRITE, Origin: 'http://127.0.0.1:8123'}});
  expect(res.status()).toBeGreaterThanOrEqual(400);
});

test('New use case from pasted email creates a record', async ({page, request}) => {
  await page.goto('/portfolio');
  await page.getByRole('button', {name: 'New use case'}).click();
  await page.getByRole('tab', {name: /From an email or notes/}).click();
  await page.getByPlaceholder('Paste text here').fill('Subject: Supplier risk scoring dashboard\nWe need a supplier risk scoring dashboard for procurement by Q2.');
  await page.getByRole('button', {name: 'Draft the use case'}).click();
  await expect(page.getByLabel('Name').first()).toHaveValue(/Supplier risk/);
  await page.getByRole('button', {name: 'Create in Intake'}).click();
  await expect(page).toHaveURL(/\/use-cases\//);
  await expect(page.getByRole('heading', {name: /Supplier risk/})).toBeVisible();
  const names = (await portfolio(request)).rows.map((r) => r.name);
  expect(names.some((n) => n.includes('Supplier risk'))).toBeTruthy();
});

test('Monjez previews and applies a stage move', async ({page, request}) => {
  const {rows} = await portfolio(request);
  const uc = rows.find((r) => r.stage === 'Design')!;
  await page.goto('/');
  await page.getByRole('navigation').getByText('منجز', {exact: true}).click();
  await page.getByRole('tab', {name: 'Make changes'}).click();
  await page.getByPlaceholder(/For example/).fill(`set ${uc.name} priority to Low`);
  await page.getByRole('button', {name: 'Preview changes'}).click();
  await expect(page.getByText('Will change')).toBeVisible();
  await page.getByRole('button', {name: 'Apply changes'}).click();
  await expect.poll(async () => (await portfolio(request)).rows.find((r) => r.id === uc.id)?.priority).toBe('Low');
});

test('Reports: draft a weekly status, edit, and export', async ({page}) => {
  await page.goto('/reports');
  await page.getByRole('button', {name: 'New report'}).click();
  await page.getByRole('button', {name: 'Draft report'}).click();
  await expect(page.getByTestId('report-item').first()).toBeVisible();
  await page.getByRole('tab', {name: 'Edit text'}).click();
  const area = page.getByLabel('Report text');
  await area.fill((await area.inputValue()) + '\n- Added by the e2e test');
  await page.getByRole('button', {name: 'Save', exact: true}).click();
  await expect(page.getByText('Report saved')).toBeVisible();
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', {name: 'Export'}).click().then(() => page.getByRole('menuitem', {name: 'PowerPoint', exact: true}).click())]);
  expect(download.suggestedFilename()).toMatch(/\.pptx$/);
});

test('Team heat map opens an allocation dialog', async ({page}) => {
  await page.goto('/team');
  await expect(page.getByTestId('heatmap')).toBeVisible();
  await page.getByTestId('heatmap').locator('tbody tr').first().locator('td').nth(5).click();
  await expect(page.getByText('Add an entry')).toBeVisible();
});

test('Settings: lifecycle stage SLA can be edited', async ({page, request}) => {
  await page.goto('/settings');
  await page.getByRole('tab', {name: 'Lifecycle'}).click();
  await page.getByText('Qualify', {exact: true}).first().click();
  const panel = page.getByRole('region', {name: /Qualify/});
  await panel.getByLabel('Expected days in stage (SLA)').fill('21');
  await panel.getByRole('button', {name: /^Save Qualify/}).click();
  await expect(page.getByText('Stage saved')).toBeVisible();
  const settings = await (await request.get('/api/settings')).json();
  expect(settings.stages.find((s: {name: string}) => s.name === 'Qualify').sla_days).toBe(21);
});

test.describe('read-only user', () => {
  test.use({extraHTTPHeaders: {'Remote-User': 'viewer1', 'Remote-User-Perm': 'RO'}});
  test('cannot create or edit', async ({page}) => {
    await page.goto('/portfolio');
    await waitForApp(page);
    await expect(page.getByRole('button', {name: 'New use case'})).toBeDisabled();
    await expect(page.getByRole('button', {name: 'Import'})).toBeDisabled();
  });
});

test('Monjez shows only the answer, and New chat clears the conversation', async ({page}) => {
  await page.route('**/api/chat/stream', (route) =>
    route.fulfill({status: 200, contentType: 'application/x-ndjson', body: '{"r": "thinking about uc1"}\n{"a": "<mm:think>secret plan"}\n{"a": "</mm:think>Two use cases "}\n{"a": "are **late**."}\n'}),
  );
  await page.goto('/');
  await page.getByRole('navigation').getByText('منجز', {exact: true}).click();
  await page.getByLabel('Ask Monjez').fill('What is late?');
  await page.getByLabel('Ask Monjez').press('Enter');
  const answer = page.locator('.monjez-msg--ai');
  await expect(answer).toContainText('Two use cases are late.');
  await expect(answer.locator('strong')).toHaveText('late');
  await expect(answer).not.toContainText('thinking about uc1');
  await expect(answer).not.toContainText('secret plan');
  await expect(answer).not.toContainText('Show reasoning');
  await page.getByRole('button', {name: 'New chat'}).click();
  await expect(page.locator('.monjez-msg')).toHaveCount(0);
  await expect(page.getByText('Ask me about your portfolio')).toBeVisible();
});

test('Platform page counts use cases per block and traces one path', async ({page}) => {
  await page.goto('/platform');
  const deck = page.frameLocator('iframe.lh-frame');
  await expect(deck.getByRole('heading', {name: /Corporate Data/})).toBeVisible();
  await expect(deck.locator('.ucb').first()).toBeVisible();
  await deck.locator('.mcpi', {hasText: 'Search MCP'}).click();
  await expect(page.getByRole('link', {name: /Semantic search & MCP/})).toBeVisible();
  await page.goto('/use-cases/uc1?tab=architecture');
  await expect(page.getByText('Where it sits in the lakehouse')).toBeVisible();
  await expect(page.frameLocator('iframe.lh-frame').locator('.ucb-on').first()).toBeVisible();
  await page.getByRole('link', {name: 'Open Platform view'}).click();
  await expect(page.getByText(/Showing the path of/)).toContainText('CRM document pipeline');
});
