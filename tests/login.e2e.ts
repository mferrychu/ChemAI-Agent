import { expect } from 'e2e';
import { test } from './support/browser-backend.js';

test('login uses the workspace branding and fits a narrow viewport', async ({ app, browser }) => {
  await app.open('/login');
  const page = browser.locator('main');
  await expect(page.getByText('ChemAIagent', { exact: true })).toBeVisible();
  const button = page.getByRole('button', { name: '登录', exact: true });

  await browser.setViewport({ width: 1440, height: 900 });
  expect(await browser.evaluate(() => {
    const card = document.querySelector('.login-card')!;
    const button = document.querySelector('button[type="submit"]')!;
    return {
      canvas: getComputedStyle(document.querySelector('main')!).backgroundColor,
      card: getComputedStyle(card).backgroundColor,
      cardBorder: getComputedStyle(card).borderTopWidth,
      button: getComputedStyle(button).backgroundColor,
      buttonText: getComputedStyle(button).color,
    };
  })).toEqual({
    canvas: 'rgb(247, 247, 244)',
    card: 'rgb(255, 255, 255)',
    cardBorder: '1px',
    button: 'rgb(208, 66, 0)',
    buttonText: 'rgb(255, 255, 255)',
  });

  for (const width of [1440, 320]) {
    await browser.setViewport({ width, height: 568 });
    await expect(page.getByLabel('账号')).toBeVisible();
    await expect(page.getByLabel('密码')).toBeVisible();
    await expect(button).toBeVisible();
    expect(await browser.evaluate(() => document.documentElement.scrollWidth === window.innerWidth)).toBe(true);
  }
});

test('keyboard login shows required fields, loading, and a failed login', async ({ app, browser }) => {
  let releaseResponse = () => {};
  const response = new Promise<void>((resolve) => {
    releaseResponse = resolve;
  });
  await browser.route('**/api/auth/login', async (route) => {
    await response;
    await route.fulfill({
      status: 401,
      json: { success: false, data: null, error: { code: 'UNAUTHORIZED', message: '账号或密码错误' } },
    });
  });

  await browser.setViewport({ width: 320, height: 568 });
  await app.open('/login');
  const page = browser.locator('main');
  const submit = page.getByRole('button', { name: '登录', exact: true });
  await submit.click();
  await expect(page.getByText('请输入账号')).toBeVisible();
  await expect(page.getByText('请输入密码')).toBeVisible();
  expect(await browser.evaluate(() => document.activeElement?.getAttribute('autocomplete'))).toBe('username');

  await browser.keyboard.press('Tab');
  expect(await browser.evaluate(() => document.activeElement?.getAttribute('autocomplete'))).toBe('current-password');
  await page.getByLabel('账号').fill('teacher01');
  await page.getByLabel('密码').fill('incorrect');
  try {
    await browser.keyboard.press('Enter');
    await expect(page.getByRole('button', { name: '登录中', exact: true })).toHaveAttribute('disabled', '');
  } finally {
    releaseResponse();
  }
  await expect(page.getByRole('alert')).toContainText('账号或密码错误');
  await expect(submit).toBeVisible();
  expect(await browser.evaluate(() => document.documentElement.scrollWidth === window.innerWidth)).toBe(true);
});
