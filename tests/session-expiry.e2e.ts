// Regression: ISSUE-001 — redirect to login if access expires during the only replay.
// Found by /qa on 2026-12-03.
// Report: .gstack/qa-reports/run-20261203T081940Z/qa-report-localhost-2026-12-03.md
import { expect } from 'e2e';
import { signIn, test } from './support/browser-backend.js';

test('session expiry between successful renewal and replay returns to login', async ({ app, browser, backend }) => {
  const sessionDuration = 7 * 24 * 60 * 60;
  const stem = '续期边界测试';
  await app.open('/teacher/questions');
  await signIn(browser, 'teacher01');
  await expect(browser.locator('.question-bank-row')).toHaveCount(3);
  await browser.locator('button').filter({ hasText: '新建题目' }).click();
  await browser.locator('#stem').fill(stem);
  await browser.locator('#options').fill('NaCl\n蔗糖');
  await browser.locator('#answer').fill('A');

  await backend.setOffset(sessionDuration - 120);
  backend.setOffsetAfterRefresh(sessionDuration + 1);
  await browser.locator('.question-bank-dialog button[type=submit]').click();

  await expect(browser.locator('h1')).toHaveText('登录');
  expect(backend.exchanges.filter(({ path }) => path === '/api/auth/refresh').map(({ status }) => status))
    .toEqual([200]);
  expect(backend.exchanges.filter(({ path, method }) => path === '/api/questions' && method === 'POST')
    .map(({ status }) => status)).toEqual([401, 401]);
  expect((await backend.questions()).some((row) => row.stem === stem)).toBe(false);
});
