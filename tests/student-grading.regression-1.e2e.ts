// Regression: ISSUE-001 — 补判再次失败时显示本次错误
// Found by /qa on 2026-12-03
// Report: .gstack/qa-reports/run-20261203T151829Z/qa-report-p1-exam-workflow-2026-12-03.md
import { expect } from 'e2e';
import { signIn, test } from './support/browser-backend.js';

test('reports a failed grading retry and allows another retry with the saved answer', async ({ app, browser, backend }) => {
  await app.open('/teacher/questions');
  await signIn(browser, 'teacher01');
  await expect(browser.locator('h1')).toHaveText('题库管理');
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const exam = await request('/api/teacher/exams', {
      method: 'POST', body: JSON.stringify({ name: '补判异常验收' }),
    });
    const url = '/api/teacher/exams/' + exam.id;
    await request(url + '/questions/1', { method: 'PUT' });
    await request(url + '/classes/1/publication', { method: 'POST' });
  });
  const page = browser.locator('body');
  const button = (name: RegExp) => page.getByRole('button', { name });
  await button(/^退出登录$/).click();
  await signIn(browser, 'student01');
  await page.getByRole('link', { name: '考试' }).click();
  await button(/^开始作答$/).click();
  await page.getByText('A. NaCl', { exact: true }).click();
  await backend.failNextGrading();
  await button(/^交\s*卷$/).click();
  await button(/^确认交卷$/).click();
  await expect(page.getByText('已交卷，答案已收，判分没完成')).toBeVisible();

  await backend.failNextGrading();
  await button(/^重试判分$/).click();
  await expect(page.getByText('答案已收，判分未完成，请重试', { exact: true })).toBeVisible();
  await app.screenshot('issue-001-after');
  await expect(page.getByText('已交卷，答案已收，判分没完成')).toBeVisible();

  await button(/^重试判分$/).click();
  await expect(page.getByText('总分 100.0')).toBeVisible();
  await expect(page.getByText('你的答案：A')).toBeVisible();
});
