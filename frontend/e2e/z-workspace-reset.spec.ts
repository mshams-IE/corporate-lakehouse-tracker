import {expect, test} from '@playwright/test';
import {portfolio, seedDemo, waitForApp, WRITE} from './helpers';

const ORIGIN = 'http://127.0.0.1:8123';

test.beforeAll(async ({playwright}, info) => {
  const baseURL = info.project.use.baseURL!;
  const request = await playwright.request.newContext({baseURL});
  await seedDemo(request, baseURL);
  await request.dispose();
});

test('Portfolio: select two use cases and delete them together', async ({page, request}) => {
  for (const name of ['Probe delete A', 'Probe delete B']) {
    const res = await request.post('/api/use-cases', {data: {fields: {name}, stage: 'Intake'}, headers: {...WRITE, Origin: ORIGIN}});
    expect(res.ok()).toBeTruthy();
  }
  await page.goto('/portfolio');
  await waitForApp(page);
  for (const name of ['Probe delete A', 'Probe delete B']) {
    await page.locator('.ag-row').filter({hasText: name}).locator('.ag-selection-checkbox').click();
  }
  await expect(page.getByText('2 selected')).toBeVisible();
  page.once('dialog', (dialog) => void dialog.accept());
  await page.getByRole('button', {name: 'Delete selected'}).click();
  await expect(page.getByText('Deleted 2 use cases')).toBeVisible();
  const names = (await portfolio(request)).rows.map((r) => r.name);
  expect(names).not.toEqual(expect.arrayContaining(['Probe delete A', 'Probe delete B']));
});

test('Settings: clear workspace needs the CLEAR confirmation, then the demo can be reloaded', async ({page, request}) => {
  await page.goto('/settings');
  await page.getByRole('tab', {name: 'Data'}).click();
  await page.getByRole('button', {name: 'Clear workspace…'}).click();
  const dialog = page.getByRole('dialog', {name: 'Clear the whole workspace?'});
  const confirm = dialog.getByRole('button', {name: 'Clear everything'});
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel('Confirmation').fill('CLEAR');
  await expect(confirm).toBeEnabled();
  await confirm.click();
  await expect(page.getByText('Workspace cleared')).toBeVisible();
  expect((await portfolio(request)).rows).toHaveLength(0);
  const state = await (await request.get('/api/state')).json();
  expect(state.has_data).toBe(false);
  await expect(page.getByRole('button', {name: 'Load demo data'})).toBeEnabled();
});

test('Settings: clear demo data removes only the sample pack', async ({page, request}) => {
  const load = await request.post('/api/settings/demo', {headers: {...WRITE, Origin: ORIGIN}});
  expect(load.ok()).toBeTruthy();
  await page.goto('/settings');
  await page.getByRole('tab', {name: 'Data'}).click();
  await expect(page.getByLabel('Current data is the sample demo pack')).toBeChecked();
  page.once('dialog', (d) => void d.accept());
  await page.getByRole('button', {name: 'Clear demo data'}).click();
  await expect(page.getByText('Demo data removed')).toBeVisible();
  expect((await portfolio(request)).rows).toHaveLength(0);
  const state = await (await request.get('/api/state')).json();
  expect(state.has_data).toBe(false);
  expect(state.is_demo).toBe(false);
  await expect(page.getByRole('button', {name: 'Load demo data'})).toBeEnabled();
});
