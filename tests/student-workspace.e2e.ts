import { expect } from 'e2e';
import { signIn, test } from './support/browser-backend.js';

test('student and teacher share default separators but retain independent widths', async ({ app, browser }) => {
  await browser.setViewport({ width: 1280, height: 720 });
  await app.open('/teacher');
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  const widths = () => browser.evaluate(() => Array.from(document.querySelectorAll('[role="separator"]'),
    (divider) => divider.getBoundingClientRect().left));
  await expect(browser.locator('[role="separator"]')).toHaveCount(2);
  const defaults = await widths();
  expect(defaults).toHaveLength(2);
  const resizeLeft = async () => {
    await browser.evaluate(() => document.querySelector<HTMLElement>('[role="separator"]')?.focus());
    await browser.keyboard.press('ArrowRight');
  };
  await resizeLeft();
  const teacherWidths = await widths();
  expect(teacherWidths[0]).toBe(defaults[0] + 16);
  await body.getByRole('button', { name: '退出登录' }).click();

  await app.open('/student/review/?tab=mistakes');
  await signIn(browser, 'student01');
  await expect(browser).toHaveURL('/student/review/?tab=mistakes');
  await expect(browser.locator('[role="separator"]')).toHaveCount(2);
  expect(await widths()).toEqual(defaults);
  await resizeLeft();
  const x = (await widths())[1] + 3;
  await browser.mouse.move(x, 120);
  await browser.mouse.down();
  await browser.mouse.move(x + 24, 120);
  await browser.mouse.up();
  const studentWidths = await widths();
  expect(studentWidths).toEqual([defaults[0] + 16, defaults[1] + 40]);
  await browser.reload();
  await expect(body.getByRole('link', { name: '复习' })).toBeVisible();
  expect(await widths()).toEqual(studentWidths);

  const input = browser.locator('#chat-message');
  await input.fill('跨面板保留草稿');
  await browser.setViewport({ width: 580, height: 700 });
  await body.getByRole('button', { name: '对话', exact: true }).click();
  await expect(input).toHaveValue('跨面板保留草稿');
  await body.getByRole('button', { name: '内容', exact: true }).click();
  await expect(input).not.toBeVisible();
  await expect(body.getByRole('heading', { name: '复习' })).toBeVisible();
  await browser.setViewport({ width: 1280, height: 720 });
  await expect(input).toHaveValue('跨面板保留草稿');

  await app.open('/student/chat/?from=legacy');
  await expect(browser).toHaveURL('/student/chat/?from=legacy');
  await expect(browser.locator('#chat-message:enabled')).toBeVisible();
  await expect(browser.locator('#chat-message:focus')).toHaveCount(1);
  await expect(input).toHaveCount(1);
  await body.getByRole('button', { name: '退出登录' }).click();
  await signIn(browser, 'teacher01');
  await expect(browser).toHaveURL('/teacher');
  await expect(browser.locator('[role="separator"]')).toHaveCount(2);
  expect(await widths()).toEqual(teacherWidths);
});
