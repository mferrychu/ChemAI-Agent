import { expect } from 'e2e';
import { signIn, test } from './support/browser-backend.js';

test('practice can reload an expired prompt and protects an exam question already issued', async ({ app, browser, backend }) => {
  await app.open('/teacher/questions');
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  await expect(body.getByRole('heading', { name: '题库管理' })).toBeVisible();
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const paper = await request('/api/teacher/exams', { method: 'POST', body: JSON.stringify({ name: '练习保护周测' }) });
    const url = '/api/teacher/exams/' + paper.id;
    await request(url + '/questions/1', { method: 'PUT' });
    await request(url + '/classes/1/publication', { method: 'POST' });
  });
  await body.getByRole('button', { name: '退出登录' }).click();
  await signIn(browser, 'student01');
  await body.getByRole('link', { name: '练习' }).click();
  await expect(body.getByText('还没有弱项记录，先做几道中档题')).toBeVisible();
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const prompt = await request('/api/student/practice/next', { method: 'POST' });
    await request('/api/student/practice/' + prompt.id + '/submit', { method: 'POST', body: JSON.stringify({ answer: 'A' }) });
  });
  await body.getByText('A. NaCl', { exact: true }).click();
  await body.getByRole('button', { name: '提交答案' }).click();
  await expect(body.getByRole('alert').filter({ hasText: '练习进度已更新' })).toBeVisible();
  await body.getByRole('button', { name: '重新领题' }).click();
  await body.getByText('A. NaCl', { exact: true }).click();
  await body.getByRole('button', { name: '提交答案' }).click();
  await expect(body.getByText('答对', { exact: true })).toBeVisible();
  await body.getByRole('button', { name: '下一题' }).click();
  await expect(body.getByLabel('目标难度 3')).toBeVisible();
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const { items } = await request('/api/student/exams');
    await request('/api/student/exams/' + items[0].id + '/start', { method: 'POST' });
  });
  await body.getByText('A. NaCl', { exact: true }).click();
  await body.getByRole('button', { name: '提交答案' }).click();
  await expect(body.getByRole('alert').filter({ hasText: '该题正在考试中' })).toBeVisible();
  await expect(body.getByText('标准答案：A')).toHaveCount(0);
  await body.getByRole('button', { name: '重新领题' }).click();
  await expect(body.getByText('当前暂无可练习的中档题')).toBeVisible();
  expect(backend.exchanges.some((item) => item.path.startsWith('/api/student/practice/') && item.status === 409)).toBe(true);
});



test('a supplied practice list follows its order and expires upon leaving the page', async ({ app, browser, backend }) => {
  await app.open('/teacher/questions');
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  await expect(body.getByRole('heading', { name: '题库管理' })).toBeVisible();
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    for (const id of [2, 3]) {
      await request('/api/questions/' + id + '/status', { method: 'PATCH', body: JSON.stringify({ status: 'approved' }) });
    }
  });
  await body.getByRole('button', { name: '退出登录' }).click();
  await signIn(browser, 'student01');
  await body.getByRole('link', { name: '练习' }).click();
  await expect(body.getByText('还没有弱项记录，先做几道中档题')).toBeVisible();
  await browser.evaluate(() => {
    history.pushState({ usr: { questionIds: [3, 2] }, key: 'practice-list', idx: 1 }, '', '/student/practice');
    window.dispatchEvent(new PopStateEvent('popstate', { state: history.state }));
  });
  await expect(body.getByText('关于氧化还原反应，下列说法正确的是')).toBeVisible();
  await body.getByText('A. 氧化剂得电子', { exact: true }).click();
  await body.getByText('B. 还原剂失电子', { exact: true }).click();
  await body.getByRole('button', { name: '提交答案' }).click();
  await body.getByRole('button', { name: '下一题' }).click();
  await expect(body.getByText('配平：Fe + O2 → Fe3O4')).toBeVisible();
  await body.getByRole('link', { name: '考试' }).click();
  await body.getByRole('link', { name: '练习' }).click();
  await expect(body.getByText('还没有弱项记录，先做几道中档题')).toBeVisible();
  expect(backend.exchanges.filter((response) => response.path === '/api/student/practice/next')).toHaveLength(4);
});
