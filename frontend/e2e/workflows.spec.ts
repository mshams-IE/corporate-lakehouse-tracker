import {expect, test} from '@playwright/test';
import {portfolio, seedDemo, waitForApp, WRITE} from './helpers';

const ORIGIN = 'http://127.0.0.1:8123';

test.beforeAll(async ({playwright}, info) => {
  const baseURL = info.project.use.baseURL!;
  const request = await playwright.request.newContext({baseURL});
  await seedDemo(request, baseURL);
  await request.dispose();
});

test('Excel import wizard maps columns, previews and commits', async ({page, request}) => {
  await page.goto('/portfolio');
  await waitForApp(page);
  await page.getByRole('button', {name: 'Import', exact: true}).click();
  const csv = 'Initiative,Status,Priority,Sponsor,Due\nImported churn model,Intake,High,Finance,2027-03-31\nImported pricing engine,Qualify,low,Sales,\n';
  await page.getByRole('dialog', {name: 'Import from Excel or CSV'}).locator('input[type="file"]').setInputFiles({name: 'tracking.csv', mimeType: 'text/csv', buffer: Buffer.from(csv)});
  await expect(page.getByText('2 rows found.')).toBeVisible();
  await page.getByRole('button', {name: 'Check the data'}).click();
  await expect(page.getByText('2 to create')).toBeVisible();
  await page.getByRole('button', {name: /Import 2 rows/}).click();
  await expect(page.getByText('Import complete')).toBeVisible();
  const names = (await portfolio(request)).rows.map((r) => r.name);
  expect(names).toEqual(expect.arrayContaining(['Imported churn model', 'Imported pricing engine']));
});

test('Board drag past an unmet gate asks for a reason', async ({page, request}) => {
  const create = await request.post('/api/use-cases', {data: {fields: {name: 'Gate probe'}, stage: 'Intake'}, headers: {...WRITE, Origin: ORIGIN}});
  expect(create.ok()).toBeTruthy();
  const id = (await create.json()).id as string;
  await page.goto('/portfolio');
  await page.getByText('Board', {exact: true}).click();
  const card = page.getByTestId(`card-${id}`);
  await expect(card).toBeVisible();
  const from = await card.boundingBox();
  const to = await page.getByTestId('column-Discover').boundingBox();
  await page.mouse.move(from!.x + 20, from!.y + 10);
  await page.mouse.down();
  await page.mouse.move(from!.x + 60, from!.y + 30, {steps: 5});
  await page.mouse.move(to!.x + 100, to!.y + 80, {steps: 15});
  await page.mouse.up();
  await expect(page.getByText('Continue with reason')).toBeVisible();
  await page.getByLabel('Reason').fill('Approved by SteerCo in the e2e test');
  await page.getByRole('button', {name: 'Continue with reason'}).click();
  await expect.poll(async () => (await portfolio(request)).rows.find((r) => r.id === id)?.stage).toBe('Discover');
  const activity = await (await request.get(`/api/use-cases/${id}`)).json();
  expect(JSON.stringify(activity.activity)).toContain('Approved by SteerCo');
});

test('Bulk edit changes several rows atomically', async ({page, request}) => {
  await page.goto('/portfolio');
  await waitForApp(page);
  await page.locator('.ag-header-select-all:not(.ag-hidden) input').first().check();
  await page.getByRole('button', {name: 'Edit selected'}).click();
  await page.getByLabel('Sponsor').fill('E2E sponsor');
  await page.getByRole('button', {name: /^Apply to/}).click();
  await expect(page.getByText(/Updated \d+ use cases/)).toBeVisible();
  const res = await (await request.get('/api/portfolio')).json();
  expect(res.rows.filter((r: {sponsor: string; state: string}) => r.state !== 'Rejected').every((r: {sponsor: string}) => r.sponsor === 'E2E sponsor')).toBeTruthy();
});

test('Saved view stores filters and can be reapplied', async ({page}) => {
  await page.goto('/portfolio?health=risk');
  await waitForApp(page);
  await page.getByRole('button', {name: 'Save view'}).click();
  await page.getByLabel('Name').fill('Risky ones');
  await page.getByRole('button', {name: 'Save', exact: true}).click();
  await expect(page.getByText('View saved')).toBeVisible();
  await page.getByRole('button', {name: 'Clear filters'}).click();
  await page.getByPlaceholder('Saved views').click();
  await page.getByRole('option', {name: 'Risky ones'}).click();
  await expect(page.getByRole('button', {name: 'Clear filters'})).toBeVisible();
});

test('Architecture editor: add a component, save and approve', async ({page, request}) => {
  const {rows} = await portfolio(request);
  const uc = rows.find((r) => r.name.includes('CRM document pipeline'))!;
  await page.goto(`/use-cases/${uc.id}`);
  await page.getByRole('tab', {name: 'Architecture'}).click();
  await expect(page.locator('.react-flow')).toBeVisible();
  await page.getByRole('button', {name: /^\+ /}).first().click();
  await expect(page.getByText('Unsaved changes')).toBeVisible();
  await page.getByRole('button', {name: 'Save', exact: true}).click();
  await expect(page.getByText('Architecture saved')).toBeVisible();
  await page.getByRole('button', {name: 'Approve revision'}).click();
  await expect(page.getByText('Approved').first()).toBeVisible();
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', {name: 'Export'}).click().then(() => page.getByText('SVG image').click())]);
  expect(download.suggestedFilename()).toMatch(/\.svg$/);
});

test('Insights and Today render without errors', async ({page}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  for (const path of ['/', '/insights', '/team', '/reports', '/settings']) {
    await page.goto(path);
    await waitForApp(page);
    await page.waitForTimeout(300);
  }
  expect(errors).toEqual([]);
});
