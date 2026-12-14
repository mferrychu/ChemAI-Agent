import { expect } from 'e2e';
import { signIn, test } from './support/browser-backend.js';

test('teacher can edit and delete a knowledge point while linked points are protected', async ({ app, browser }) => {
  await app.open('/teacher/knowledge');
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  const dialog = body.getByRole('dialog');
  await body.getByRole('button', { name: '创建知识点' }).click();
  await dialog.getByLabel('名称').fill('新建测试点');
  await dialog.getByRole('button', { name: '创建知识点' }).click();
  await expect(body.getByRole('heading', { name: '新建测试点', exact: true })).toBeVisible();
  await body.getByRole('button', { name: '修改知识点' }).click();
  await expect(dialog.getByLabel('名称')).toHaveValue('新建测试点');
  await dialog.getByLabel('名称').fill('修改后知识点');
  await dialog.getByLabel('别名').fill('测试别名');
  await dialog.getByRole('button', { name: '保存修改' }).click();
  await expect(body.getByText('别名：测试别名')).toBeVisible();
  await body.getByRole('button', { name: '删除知识点' }).click();
  await dialog.getByRole('button', { name: '取消' }).click();
  await expect(body.getByRole('button', { name: '修改后知识点' })).toBeVisible();
  await body.getByRole('button', { name: '删除知识点' }).click();
  await dialog.getByRole('button', { name: '删除知识点', exact: true }).click();
  await expect(body.getByRole('button', { name: '修改后知识点' })).toHaveCount(0);
  await body.getByRole('button', { name: '氧化还原', exact: true }).click();
  await body.getByRole('button', { name: '删除知识点' }).click();
  await dialog.getByRole('button', { name: '删除知识点', exact: true }).click();
  await expect(dialog.getByRole('alert')).toContainText('仍有关联题目');
});

test('teacher can classify a question from its card and filter by that knowledge point', async ({ app, browser }) => {
  await app.open('/teacher/questions');
  await signIn(browser, 'teacher01');
  const card = browser.locator('.question-bank-row').filter({ hasText: '属于电解质' });
  await card.getByRole('button', { name: '查看', exact: true }).click();
  const body = browser.locator('body');
  const dialog = body.getByRole('dialog');
  await expect(dialog).toContainText('标准答案');
  await dialog.getByRole('button', { name: '关闭' }).click();
  await card.getByRole('button', { name: '调整知识点' }).click();
  await dialog.getByRole('checkbox', { name: '氧化还原反应', exact: true }).click();
  await dialog.getByRole('spinbutton', { name: '氧化还原反应权重' }).fill('2');
  await dialog.getByRole('button', { name: '保存归类' }).click();
  await expect(card).toContainText('氧化还原反应');
  const search = body.getByRole('textbox', { name: '搜索题库管理' });
  await search.fill('氧化还原反应');
  await expect(card).toBeVisible();
  await search.fill('无匹配题目的搜索词');
  await expect(body.getByText('没有匹配的题目。')).toBeVisible();
});

test('teacher merges knowledge points and the student weak points refresh', async ({ app, browser, backend }) => {
  await app.open('/teacher/knowledge');
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  await body.getByRole('link', { name: '知识点' }).click();
  await expect(body.getByRole('heading', { name: '知识点', exact: true })).toBeVisible();
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    await request('/api/questions/1/classification', {
      method: 'PUT', body: JSON.stringify({ links: [{ knowledge_point_id: 1 }, { knowledge_point_id: 2, weight: 2 }] }),
    });
    for (const name of ['归类测试甲', '归类测试乙']) {
      const paper = await request('/api/teacher/exams', { method: 'POST', body: JSON.stringify({ name }) });
      const url = '/api/teacher/exams/' + paper.id;
      await request(url + '/questions/1', { method: 'PUT' });
      await request(url + '/classes/1/publication', { method: 'POST' });
    }
  });
  await body.getByRole('button', { name: '退出登录' }).click();
  await signIn(browser, 'student01');
  await expect(body.getByRole('link', { name: '考试' })).toBeVisible();
  const before = await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const { items } = await request('/api/student/exams');
    for (const row of items) {
      const url = '/api/student/exams/' + row.id;
      await request(url + '/start', { method: 'POST' });
      await request(url + '/submit', { method: 'POST', body: JSON.stringify({ answers: { 1: 'B' } }) });
    }
    await request('/api/teacher/knowledge').catch(() => {});
    return request('/api/student/weak-points');
  });
  expect(before.map((point) => point.name)).toEqual(['氧化还原', '氧化还原反应']);
  expect(backend.exchanges.some((exchange) => exchange.path === '/api/teacher/knowledge' && exchange.status === 403)).toBe(true);
  await body.getByRole('button', { name: '退出登录' }).click();
  await signIn(browser, 'teacher01');
  await body.getByRole('link', { name: '知识点' }).click();
  await body.getByText('氧化还原反应', { exact: true }).click();
  await body.getByRole('button', { name: '合并到…' }).click();
  const dialog = body.getByRole('dialog');
  await dialog.getByRole('combobox', { name: '合并目标' }).click();
  await body.getByText('氧化还原', { exact: true }).last().click();
  await dialog.getByRole('button', { name: '确认合并' }).click();
  await expect(dialog).toHaveCount(0);
  await expect(body.getByText('别名：氧化还原反应')).toBeVisible();
  await expect(body.getByText('氧化还原反应', { exact: true })).toHaveCount(0);
  await body.getByRole('button', { name: '退出登录' }).click();
  await signIn(browser, 'student01');
  await expect(body.getByRole('link', { name: '考试' })).toBeVisible();
  const after = await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    return request('/api/student/weak-points');
  });
  expect(after.map(({ name, attempt_count }) => ({ name, attempt_count }))).toEqual([{ name: '氧化还原', attempt_count: 2 }]);
});
