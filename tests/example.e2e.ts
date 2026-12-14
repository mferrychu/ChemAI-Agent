import { expect } from 'e2e';
import { signIn, test } from './support/browser-backend.js';

test('teacher can rename a recent task and must confirm its deletion', async ({ app, browser }) => {
  await app.open('/teacher');
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  await body.getByRole('button', { name: '新建任务', exact: true }).click();
  await body.getByRole('button', { name: '管理任务：新任务' }).click();
  await body.getByRole('menuitem', { name: '重命名' }).click();
  const dialog = body.getByRole('dialog');
  await dialog.getByLabel('任务名称').fill('氧化还原备课');
  await dialog.getByRole('button', { name: '保存名称' }).click();
  await expect(body.getByRole('heading', { name: '氧化还原备课' })).toBeVisible();
  await browser.reload();
  const menu = body.getByRole('button', { name: '管理任务：氧化还原备课' });
  const requestDelete = async () => {
    await menu.click();
    await body.getByRole('menuitem', { name: '删除任务' }).click();
  };
  await requestDelete();
  await dialog.getByRole('button', { name: '取消' }).click();
  await expect(menu).toBeVisible();
  await requestDelete();
  await dialog.getByRole('button', { name: '删除任务', exact: true }).click();
  await expect(menu).toHaveCount(0);
  await expect(body.getByRole('heading', { name: '历史对话' })).toBeVisible();
  await browser.reload();
  await expect(menu).toHaveCount(0);
});

test('teacher creates exactly one question after access expires', async ({ app, browser, backend }) => {
  const stem = '电解质测试';
  await app.open('/');
  await expect(browser.locator('h1')).toHaveText('登录');
  await signIn(browser, 'teacher01');
  await expect(browser.locator('h1')).toHaveText('选题组卷');
  const contentLinks = browser.locator('.workspace-content-bar a');
  await expect(contentLinks.first()).toHaveText('选题组卷');
  await expect(contentLinks.nth(1)).toHaveText('试卷审阅');
  await browser.locator('aside').getByRole('link', { name: '题库', exact: true }).click();
  await expect(browser.locator('h1')).toHaveText('题库管理');
  await expect(browser.locator('.question-bank-footer')).toContainText('新建题目');
  await expect(browser.locator('.question-bank-row')).toHaveCount(3);
  await browser.locator('button').filter({ hasText: '新建题目' }).click();
  await expect(browser.locator('.question-bank-dialog label')).toHaveCount(6);
  await browser.locator('textarea[id=stem]').fill(stem);
  await browser.locator('textarea[id=options]').fill('NaCl\n蔗糖');
  await browser.locator('input[id=answer]').fill('C');
  await browser.locator('.question-bank-dialog button[type=submit]').click();
  await expect(browser.locator('.question-bank-dialog [role=alert]')).toContainText('标准答案必须对应已有选项');
  await expect(browser.locator('textarea[id=stem]')).toHaveValue(stem);

  await backend.setOffset(30 * 60 + 1);
  await browser.locator('input[id=answer]').fill('A');
  await browser.locator('.question-bank-dialog button[type=submit]').click();
  await expect(browser.locator('.question-bank-list')).toContainText(stem);
  const attempts = backend.exchanges.filter(({ path, method }) => path === '/api/questions' && method === 'POST');
  expect(attempts.map(({ status }) => status)).toEqual([422, 401, 201]);
  expect(attempts[1].body).toEqual(attempts[2].body);
  expect(backend.exchanges.filter(({ path }) => path === '/api/auth/refresh')).toHaveLength(1);
  expect((await backend.questions()).filter((row) => row.stem === stem)).toHaveLength(1);
  await browser.reload();
  await expect(browser.locator('.question-bank-list')).toContainText(stem);
});

test('student returns to the exams page when opening the teacher route', async ({ app, browser, backend }) => {
  await app.open('/teacher/questions');
  await expect(browser.locator('h1')).toHaveText('登录');
  await signIn(browser, 'student01');
  await expect(browser.locator('h1')).toHaveText('考试');
  const account = browser.locator('aside[aria-label="学生功能"] .workspace-account');
  await expect(account).toContainText('学生一');
  await expect(account).toContainText('学生');
  await app.open('/teacher/questions');
  await expect(browser.locator('h1')).toHaveText('考试');
  await app.open('/teacher');
  await expect(browser.locator('h1')).toHaveText('考试');
  expect(backend.exchanges.some(({ path }) => path === '/api/questions')).toBe(false);
});

test('overlapping requests share a renewal and an expired session returns to login', async ({ app, browser, backend }) => {
  await app.open('/');
  await signIn(browser, 'teacher01');
  await browser.locator('aside').getByRole('link', { name: '题库', exact: true }).click();
  await expect(browser.locator('.question-bank-row')).toHaveCount(3);
  await browser.route(/\/api\/questions\?denied=\d+$/, async (route) => {
    const status = Number(new URL(route.request.url).searchParams.get('denied'));
    if (status === 0) return route.abort();
    await route.fulfill({
      status,
      json: { success: false, data: null, error: { code: 'DENIED', message: '请求被拒绝' } },
    });
  });
  const failures = await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    return Promise.all([401, 403, 0].map((status) =>
      request('/api/questions?denied=' + status).then(() => 'unexpected success', (error) => error.status ?? 0),
    ));
  });
  expect(failures).toEqual([401, 403, 0]);
  expect(backend.exchanges.filter(({ path }) => path === '/api/auth/refresh')).toHaveLength(0);

  await backend.setOffset(30 * 60 + 1);
  const counts = await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const [questions, classes] = await Promise.all([request('/api/questions'), request('/api/classes')]);
    return [questions.length, classes.length];
  });
  expect(counts).toEqual([3, 1]);
  expect(backend.exchanges.filter(({ path }) => path === '/api/auth/refresh')).toHaveLength(1);
  await backend.setOffset(7 * 24 * 60 * 60 + 1);
  await browser.reload();
  await expect(browser.locator('h1')).toHaveText('登录');
  expect(backend.exchanges.filter(({ path }) => path === '/api/auth/refresh').map(({ status }) => status))
    .toEqual([200, 401]);
});

test('teacher returns to the permitted report after logging in', async ({ app, browser, backend }) => {
  await app.open('/teacher/class?classId=1');
  await signIn(browser, 'teacher01');
  await expect(browser.locator('h1')).toHaveText('班级报告', { timeout: 30_000 });
  await expect(browser.locator('body').getByRole('combobox', { name: '班级' })).toBeVisible();
  const location = await browser.evaluate(() => window.location.pathname + window.location.search);
  expect(location).toBe('/teacher/class?classId=1');
  expect(backend.exchanges.some(({ path }) => path === '/api/classes')).toBe(true);
  await browser.locator('body').getByRole('button', { name: '退出登录' }).click();
  await app.open('/login');
  await browser.evaluate(() => {
    history.replaceState({ ...history.state, usr: { target: { pathname: '//example.invalid/' } } }, '');
  });
  await browser.reload();
  await signIn(browser, 'teacher01');
  await expect(browser.locator('h1')).toHaveText('选题组卷', { timeout: 30_000 });
  await expect(browser.locator('#chat-message:enabled')).toBeVisible();
  await expect(browser.locator('.workspace-right')).toContainText('属于电解质');
});
