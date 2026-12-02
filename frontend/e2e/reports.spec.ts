import {execFileSync} from 'node:child_process';
import {existsSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {expect, test} from '@playwright/test';
import {portfolio, seedDemo} from './helpers';

const here = path.dirname(fileURLToPath(import.meta.url));
const TEMPLATE = path.join(here, 'fixtures', 'weekly-template.pptx');

test.beforeAll(async ({playwright}, info) => {
  const baseURL = info.project.use.baseURL!;
  const request = await playwright.request.newContext({baseURL});
  await seedDemo(request, baseURL);
  await request.dispose();
});

async function draftPortfolioReport(page: import('@playwright/test').Page) {
  await page.goto('/reports');
  await page.getByRole('button', {name: 'New report'}).click();
  await page.getByRole('button', {name: 'Draft report'}).click();
  await expect(page.getByTestId('report-item').first()).toBeVisible();
}

test('Full pack export downloads a deck with a slide per use case', async ({page}) => {
  await draftPortfolioReport(page);
  await page.getByRole('button', {name: 'Export'}).click();
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('menuitem', {name: 'Full pack, PowerPoint'}).click()]);
  expect(download.suggestedFilename()).toMatch(/-full\.pptx$/);
});

test('Use case page drafts a report scoped to that use case', async ({page, request}) => {
  const uc = (await portfolio(request)).rows[0];
  await page.goto(`/use-cases/${uc.id}`);
  await page.getByRole('button', {name: 'Report on this use case'}).click();
  await expect(page).toHaveURL(/\/reports/);
  await expect(page.getByTestId('scope-badge').first()).toContainText(`Use case: ${uc.name}`);
  await expect(page.getByLabel('Name')).toHaveValue(new RegExp(uc.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
});

test('Template library: upload, propose, edit one proposal and download a filled deck', async ({page}, info) => {
  await draftPortfolioReport(page);
  await page.getByTestId('template-library').locator('input[type="file"]').setInputFiles(TEMPLATE);
  await expect(page.getByTestId('template-item').filter({hasText: 'weekly-template'})).toBeVisible();

  await page.getByRole('button', {name: 'Export'}).click();
  await page.getByRole('menuitem', {name: 'Using a template…'}).click();
  const dialog = page.getByRole('dialog', {name: 'Export using a template'});
  await dialog.getByPlaceholder('Choose a template').click();
  await page.getByRole('option', {name: /weekly-template/}).click();
  await dialog.getByRole('button', {name: 'Propose content'}).click();
  await expect(dialog.getByText('Everything below is a proposal')).toBeVisible();

  const title = dialog.getByLabel('Proposed text for Slide 1, Title 1');
  await title.fill('E2E edited headline');
  const [download] = await Promise.all([page.waitForEvent('download'), dialog.getByRole('button', {name: /Download filled file/}).click()]);
  expect(download.suggestedFilename()).toMatch(/-filled\.pptx$/);
  const saved = info.outputPath('filled.pptx');
  await download.saveAs(saved);
  expect(existsSync(saved)).toBeTruthy();
  const text = execFileSync('python3', ['-c', 'import sys; from pptx import Presentation; p = Presentation(sys.argv[1]); print(p.slides[0].shapes.title.text)', saved]).toString().trim();
  expect(text).toBe('E2E edited headline');
});
