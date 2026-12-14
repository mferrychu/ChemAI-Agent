import { expect } from 'e2e';
import { signIn, test } from './support/browser-backend.js';

test('管理员按发布班级查看成绩，筛选人员并翻页', async ({ app, browser, backend }) => {
  await backend.seedAdminScenario();
  await app.open('/');
  await signIn(browser, 'admin');
  await expect(browser).toHaveURL('/admin');
  const main = browser.locator('main');
  const currentSection = browser.locator('nav[aria-label="管理后台"] [aria-current="page"]');
  await expect(currentSection).toHaveText('班级');
  await expect(main.getByText('班级列表', { exact: true })).toBeVisible();
  await browser.setViewport({ width: 1440, height: 900 });
  await app.screenshot('admin-workspace-classes');
  await main.getByRole('button', { name: '高一（1）班', exact: true }).click();
  await main.getByRole('button', { name: '查看成绩 · 管理员测试周测' }).click();
  await expect(main.getByRole('row').filter({ hasText: '学生一' })).toContainText('0.0');
  const resultPosition = () => browser.evaluate(() => {
    const title = Array.from(document.querySelectorAll('.ant-card-head-title'))
      .find((node) => node.textContent === '成绩 · 管理员测试周测');
    const heading = title?.querySelector('h3') ?? title;
    const bounds = heading?.getBoundingClientRect();
    const firstResult = title?.closest('.ant-card')?.querySelector('tbody tr[data-row-key]')?.getBoundingClientRect();
    return {
      focused: heading === document.activeElement,
      inViewport: Boolean(bounds && bounds.top >= 0 && bounds.bottom <= window.innerHeight),
      firstResultVisible: Boolean(firstResult && firstResult.top >= 0 && firstResult.bottom <= window.innerHeight),
    };
  });
  expect(await resultPosition()).toEqual({ focused: true, inViewport: true, firstResultVisible: true });
  await main.getByRole('button', { name: '查看成绩 · 管理员测试周测' }).click();
  expect(await resultPosition()).toEqual({ focused: true, inViewport: true, firstResultVisible: true });
  await expect(main.getByRole('row').filter({ hasText: '已交卷，待判分' })).toContainText('—');
  await main.getByRole('button', { name: '返回班级列表' }).click();
  await main.getByRole('button', { name: '管理员测试二班', exact: true }).click();
  await expect(main.getByRole('button', { name: '查看成绩 · 管理员测试周测' })).toBeVisible();
  await expect(main.getByRole('row').filter({ hasText: '学生一' })).toContainText('student01');
  await main.getByRole('button', { name: '查看成绩 · 管理员测试周测' }).click();
  await expect(main.getByRole('row').filter({ hasText: '测试学生03' }).last()).toContainText('80.0');
  await expect(main.getByRole('row').filter({ hasText: '学生一' })).toHaveCount(1);

  await browser.locator('nav[aria-label="管理后台"]').getByRole('button', { name: '人员' }).click();
  await main.getByLabel('姓名').fill('测试学生');
  await main.getByRole('button', { name: /^查\s*询$/ }).click();
  await expect(main.getByRole('button', { name: '测试学生01', exact: true })).toBeVisible();
  await expect(main.getByRole('button', { name: '测试学生23', exact: true })).toHaveCount(0);
  await main.getByRole('button', { name: 'Page 2' }).click();
  await expect(currentSection).toHaveText('人员');
  await main.getByRole('button', { name: '测试学生23', exact: true }).click();
  await expect(main.getByRole('heading', { name: '测试学生23 · 学习记录' })).toBeVisible();
  await main.getByRole('button', { name: '返回人员列表' }).click();
  await expect(main.getByLabel('姓名')).toHaveValue('测试学生');
  await expect(main.getByRole('button', { name: '测试学生23', exact: true })).toBeVisible();
  await expect(main.getByRole('button', { name: '测试学生01', exact: true })).toHaveCount(0);
});

test('管理员查看学生学习记录、重试失败的读取并识别空态', async ({ app, browser, backend }) => {
  await backend.seedAdminScenario();
  await app.open('/admin');
  await signIn(browser, 'admin');
  const main = browser.locator('main');
  await browser.locator('nav[aria-label="管理后台"]').getByRole('button', { name: '人员' }).click();
  backend.failNextRead(/\/api\/admin\/students\/\d+\/practice$/);
  await main.getByRole('button', { name: '学生一', exact: true }).click();
  await expect(main.getByRole('heading', { name: '学生一 · 学习记录' })).toBeVisible();
  await expect(main).toContainText('读取测试失败');
  await main.getByRole('button', { name: /^重\s*试$/ }).click();
  await expect(main).toContainText('最近一次复习结果');
  await expect(main).toContainText('尚未复习');
  const practice = 'main [aria-label="练习记录"]';
  await expect(browser.locator(practice + ' tbody tr[data-row-key]')).toHaveCount(20);
  await main.getByRole('region', { name: '练习记录' }).getByRole('button', { name: 'Page 2' }).click();
  await expect(browser.locator(practice + ' tbody tr[data-row-key]')).toHaveCount(1);

  await main.getByRole('button', { name: '返回人员列表' }).click();
  await main.getByRole('button', { name: '学生二', exact: true }).click();
  await expect(main).toContainText('还没有学习记录');
  await expect(main).toContainText('还没有练习记录');
  await expect(main).toContainText('还没有复习任务或复习结果');
});

for (const [username, destination] of [['teacher01', '/teacher'], ['student01', '/student']]) {
  test(username + ' 登录后不能访问管理员查询', async ({ app, browser, backend }) => {
    await app.open('/admin');
    await expect(browser.locator('h1')).toHaveText('登录');
    await signIn(browser, username);
    await expect(browser).toHaveURL(destination);
    await expect(browser.locator('#chat-message:enabled')).toBeVisible();
    await app.open('/admin');
    await expect(browser).toHaveURL(destination);
    await expect(browser.locator('#chat-message:enabled')).toBeVisible();
    expect(backend.exchanges.some(({ path }) => path.startsWith('/api/admin/'))).toBe(false);
  });
}
