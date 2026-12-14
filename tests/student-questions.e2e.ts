import { expect } from 'e2e';
import { signIn, test } from './support/browser-backend.js';

test('students search the read-only question bank with server pagination and retry', async ({ app, browser, backend }) => {
  await app.open('/teacher/questions');
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  await expect(body.getByRole('heading', { name: '题库管理' })).toBeVisible();
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    for (let index = 1; index <= 21; index += 1) {
      const question = await request('/api/questions', {
        method: 'POST',
        body: JSON.stringify({ stem: '分页练习题 ' + index, type: 'fill', answer: '隐藏答案', difficulty: 2 }),
      });
      await request('/api/questions/' + question.id + '/status', {
        method: 'PATCH', body: JSON.stringify({ status: 'approved' }),
      });
    }
  });
  await body.getByRole('button', { name: '退出登录' }).click();
  await signIn(browser, 'student01');
  await browser.evaluate(() => {
    const fetchNormally = window.fetch;
    window.fetch = async (input, init) => {
      if (String(input).startsWith('/api/student/questions?')) {
        window.fetch = fetchNormally;
        await new Promise<void>((resolve) => window.addEventListener('release-question-search', () => resolve(), { once: true }));
      }
      return fetchNormally(input, init);
    };
  });
  backend.failNextRead(/^\/api\/student\/questions$/);
  await body.getByRole('link', { name: '题库' }).click();
  await expect(body.getByRole('status').filter({ hasText: '正在加载题目' })).toBeVisible();
  await browser.evaluate(() => window.dispatchEvent(new Event('release-question-search')));
  await expect(body.getByText('读取测试失败')).toBeVisible();
  await body.getByRole('button', { name: /重\s*试/ }).click();
  const search = body.getByRole('textbox', { name: '题干关键词' });
  await search.fill('分页练习题');
  await body.getByRole('button', { name: /搜\s*索/ }).click();
  await expect(body.getByText('分页练习题 20', { exact: true })).toBeVisible();
  await body.getByText('2', { exact: true }).click();
  await expect(body.getByText('分页练习题 21', { exact: true })).toBeVisible();
  await expect(body.getByText('隐藏答案', { exact: true })).toHaveCount(0);
  await search.fill('没有命中的关键词');
  await body.getByRole('button', { name: /搜\s*索/ }).click();
  await expect(body.getByText('没有匹配的题目')).toBeVisible();
  const pages = backend.exchanges.filter(({ path }) => path === '/api/student/questions')
    .map(({ search }) => new URLSearchParams(search).get('page'));
  expect(pages.slice(-2)).toEqual(['2', '1']);
});
