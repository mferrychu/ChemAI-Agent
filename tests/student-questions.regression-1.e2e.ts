// Regression: ISSUE-001 — 学生题库末页失效后回到可用页
// Found by /qa on 2026-12-07
// Report: .gstack/qa-reports/run-20261207T154722Z/qa-report-student-search-practice-tutor-2026-12-07.md
import { expect } from 'e2e';
import { signIn, test } from './support/browser-backend.js';

test('student search recovers when the last page becomes unavailable during an exam', async ({ app, browser, backend }) => {
  await app.open('/teacher/questions');
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  await expect(body.getByRole('heading', { name: '题库管理' })).toBeVisible();
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const paper = await request('/api/teacher/exams', {
      method: 'POST', body: JSON.stringify({ name: '末页保护周测' }),
    });
    for (let index = 1; index <= 21; index += 1) {
      const question = await request('/api/questions', {
        method: 'POST',
        body: JSON.stringify({ stem: '末页题库 ' + index, type: 'fill', answer: 'NaCl', difficulty: 2 }),
      });
      await request('/api/questions/' + question.id + '/status', {
        method: 'PATCH', body: JSON.stringify({ status: 'approved' }),
      });
      if (index === 21) {
        await request('/api/teacher/exams/' + paper.id + '/questions/' + question.id, { method: 'PUT' });
      }
    }
    await request('/api/teacher/exams/' + paper.id + '/classes/1/publication', { method: 'POST' });
  });
  await body.getByRole('button', { name: '退出登录' }).click();
  await signIn(browser, 'student01');
  await body.getByRole('link', { name: '题库' }).click();
  await body.getByRole('textbox', { name: '题干关键词' }).fill('末页题库');
  await body.getByRole('button', { name: /搜\s*索/ }).click();
  await expect(body.getByText('末页题库 20', { exact: true })).toBeVisible();

  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const { items } = await request('/api/student/exams');
    await request('/api/student/exams/' + items[0].id + '/start', { method: 'POST' });
  });
  await body.getByText('2', { exact: true }).click();
  await expect(body.getByText('末页题库 20', { exact: true })).toBeVisible();
  await expect(body.getByText('末页题库 21', { exact: true })).toHaveCount(0);
  const pages = backend.exchanges.filter(({ path }) => path === '/api/student/questions')
    .map(({ search }) => new URLSearchParams(search).get('page'));
  expect(pages.slice(-2)).toEqual(['2', '1']);
});
