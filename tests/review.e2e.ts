import { expect } from 'e2e';
import { signIn, test } from './support/browser-backend.js';

test('exam mistakes can be reviewed and are hidden during another exam', async ({ app, browser, backend }) => {
  await app.open('/teacher/questions');
  await signIn(browser, 'teacher01');
  await expect(browser.locator('h1')).toHaveText('题库管理');
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    for (const name of ['第一次周测', '第二次周测']) {
      const paper = await request('/api/teacher/exams', { method: 'POST', body: JSON.stringify({ name }) });
      const url = '/api/teacher/exams/' + paper.id;
      await request(url + '/questions/1', { method: 'PUT' });
      await request(url + '/classes/1/publication', { method: 'POST' });
    }
  });
  const body = browser.locator('body');
  const button = (name: string) => body.getByRole('button', { name: new RegExp('^' + [...name].join('\\s*') + '$') });
  await button('退出登录').click();
  await signIn(browser, 'student01');
  await body.getByRole('link', { name: '考试' }).click();
  const first = browser.locator('tbody tr').filter({ hasText: '第一次周测' });
  await first.getByRole('button', { name: '开始作答' }).click();
  await body.getByText('B. 蔗糖', { exact: true }).click();
  await button('交卷').click();
  await button('确认交卷').click();
  await body.getByRole('link', { name: '看错题' }).click();
  await expect(body.getByRole('tab', { name: '全部错题' })).toBeVisible();
  await body.getByText('仅看在队').click();
  await button('重做').click();
  await body.getByText('A. NaCl', { exact: true }).click();
  await button('提交答案').click();
  await expect(body.getByText('答对', { exact: true })).toBeVisible();
  await expect(body.getByText('上次答案：B')).toBeVisible();

  await body.getByRole('link', { name: '考试' }).click();
  const second = browser.locator('tbody tr').filter({ hasText: '第二次周测' });
  await second.getByRole('button', { name: '开始作答' }).click();
  await expect(body.getByText('已答 0 道 / 共 1 道')).toBeVisible();
  await button('返回考试列表').click();
  await body.getByRole('link', { name: '复习' }).click();
  await body.getByRole('tab', { name: '全部错题' }).click();
  await expect(body.getByText('没有符合条件的错题')).toBeVisible();
  expect(backend.exchanges.some((exchange) => exchange.path === '/api/student/review/1' && exchange.method === 'POST' && exchange.status === 200)).toBe(true);
});
