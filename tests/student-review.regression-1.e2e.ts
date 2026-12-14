// Regression: ISSUE-001 — 完成末页复习后继续显示剩余到期题
// Found by /qa on 2026-12-04
// Report: .gstack/qa-reports/run-20261204T040608Z/qa-report-localhost-2026-12-04.md
import { expect } from 'e2e';
import { signIn, test } from './support/browser-backend.js';

test('returns to the last available review page after completing its final task', async ({ app, browser, backend }) => {
  await app.open('/teacher/questions');
  await signIn(browser, 'teacher01');
  await expect(browser.locator('h1')).toHaveText('题库管理');
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const paper = await request('/api/teacher/exams', { method: 'POST', body: JSON.stringify({ name: '复习分页验收' }) });
    const url = '/api/teacher/exams/' + paper.id;
    for (let index = 1; index <= 21; index += 1) {
      const row = await request('/api/questions', { method: 'POST', body: JSON.stringify({
        stem: '分页复习题 ' + index, type: 'fill', answer: 'NaCl', difficulty: 2,
      }) });
      await request('/api/questions/' + row.id + '/status', { method: 'PATCH', body: JSON.stringify({ status: 'approved' }) });
      await request(url + '/questions/' + row.id, { method: 'PUT' });
    }
    await request(url + '/classes/1/publication', { method: 'POST' });
  });
  const body = browser.locator('body');
  await body.getByRole('button', { name: '退出登录' }).click();
  await signIn(browser, 'student01');
  await expect(body.getByRole('link', { name: '考试' })).toBeVisible();
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const { items } = await request('/api/student/exams');
    const url = '/api/student/exams/' + items[0].id;
    await request(url + '/start', { method: 'POST' });
    await request(url + '/submit', { method: 'POST', body: JSON.stringify({ answers: {} }) });
  });
  await backend.setOffset(86400);
  await body.getByRole('link', { name: '复习' }).click();
  const reviewButtons = body.getByRole('button', { name: '开始复习' });
  await expect(reviewButtons).toHaveCount(20);
  await browser.locator('.ant-pagination-item-2').click();
  await expect(reviewButtons).toHaveCount(1);
  await reviewButtons.click();
  await body.getByLabel('第 1 题答案').fill('NaCl');
  await body.getByRole('button', { name: '提交答案' }).click();
  await expect(body.getByText('答对', { exact: true })).toBeVisible();
  await body.getByRole('button', { name: '返回复习列表' }).click();
  await expect(reviewButtons).toHaveCount(20);
  await expect(body.getByText('分页复习题 21', { exact: true })).toHaveCount(0);
});
