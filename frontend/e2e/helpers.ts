import {expect, type APIRequestContext, type Page} from '@playwright/test';

export const WRITE = {'X-Tracker-Write': '1'};

export async function seedDemo(request: APIRequestContext, baseURL: string) {
  await request.post('/api/settings/demo', {headers: {...WRITE, Origin: baseURL}});
}

export async function portfolio(request: APIRequestContext) {
  const res = await request.get('/api/portfolio');
  expect(res.ok()).toBeTruthy();
  return (await res.json()) as {rows: {id: string; name: string; stage: string; version: number; next_milestone: string; priority: string}[]; stages: string[]};
}

export async function waitForApp(page: Page) {
  await expect(page.getByText('Use Case Command Center')).toBeVisible();
}
