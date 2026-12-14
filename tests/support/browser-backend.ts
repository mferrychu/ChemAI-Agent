import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { existsSync } from 'node:fs';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import { test as webTest, type Browser } from '@e2e-dev/web';

type Exchange = { path: string; search: string; method: string; status: number; body?: string };
type Backend = {
  exchanges: Exchange[];
  setOffset(seconds: number): Promise<void>;
  interruptNextSubmit(accepted: boolean): void;
  interruptNextResult(): void;
  failNextGrading(): Promise<void>;
  setOffsetAfterRefresh(seconds: number): void;
  seedAdminScenario(): Promise<void>;
  seedReportScenario(): Promise<void>;
  failNextRead(path: RegExp): void;
  questions(): Promise<{ stem: string }[]>;
};

export const test = webTest.extend<{ backend: Backend }>({
  backend: async ({ browser }, use) => {
    const temp = await mkdtemp(join(tmpdir(), 'chemai-e2e-'));
    const offset = join(temp, 'clock-offset');
    await writeFile(offset, '0');
    const python = process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python';
    const server = spawn(existsSync(python) ? python : 'python', ['-m', 'backend.tests.browser_server', temp], {
      stdio: ['ignore', 'pipe', 'inherit'],
    });
    const output = createInterface({ input: server.stdout });
    const closed = once(server, 'close');
    try {
      const [port] = await Promise.race([
        once(output, 'line'),
        closed.then(([code]) => { throw new Error('测试后端提前退出，退出码 ' + code); }),
      ]);
      const base = 'http://127.0.0.1:' + port;
      const exchanges: Exchange[] = [];
      let offsetAfterRefresh: number | undefined;
      let interruptedSubmit: boolean | undefined;
      let interruptedResult = false;
      let failedRead: RegExp | undefined;
      await browser.route('**/api/**', async (route) => {
        const { url, method, headers, postData } = route.request;
        const { pathname: path, search } = new URL(url);
        const interrupt = path.endsWith('/submit') ? interruptedSubmit : undefined;
        if (interrupt !== undefined) interruptedSubmit = undefined;
        if (interrupt === false) return route.abort();
        if (interruptedResult && /\/student\/exams\/\d+\/result$/.test(path)) {
          interruptedResult = false;
          return route.abort();
        }
        if (method === 'GET' && failedRead?.test(path)) {
          failedRead = undefined;
          return route.fulfill({
            status: 500,
            json: { success: false, data: null, error: { code: 'TEST_FAILURE', message: '读取测试失败' } },
          });
        }
        const authorization = headers.authorization;
        const response = await fetch(base + path + search, {
          method,
          headers: {
            ...(authorization ? { Authorization: authorization } : {}),
            ...(postData ? { 'Content-Type': 'application/json' } : {}),
          },
          body: postData,
        });
        exchanges.push({ path, search, method, status: response.status, body: path === '/api/questions' ? postData : undefined });
        if (path === '/api/auth/refresh' && response.ok && offsetAfterRefresh !== undefined) {
          const seconds = offsetAfterRefresh;
          offsetAfterRefresh = undefined;
          await writeFile(offset, String(seconds));
        }
        if (interrupt === true) return route.abort();
        await route.fulfill({ status: response.status, json: await response.json() });
      });
      await use({
        exchanges,
        interruptNextSubmit: (accepted) => { interruptedSubmit = accepted; },
        interruptNextResult: () => { interruptedResult = true; },
        failNextGrading: () => writeFile(join(temp, 'grading-failure'), ''),
        setOffset: (seconds) => writeFile(offset, String(seconds)),
        setOffsetAfterRefresh: (seconds) => { offsetAfterRefresh = seconds; },
        async seedReportScenario() {
          const seed = spawn(existsSync(python) ? python : 'python', [
            '-m', 'backend.tests.report_data', join(temp, 'browser.db'),
          ], { stdio: 'inherit' });
          const [code] = await once(seed, 'close');
          if (code !== 0) throw new Error('报告测试数据初始化失败，退出码 ' + code);
        },
        async seedAdminScenario() {
          const seed = spawn(existsSync(python) ? python : 'python', [
            '-m', 'backend.tests.admin_data', join(temp, 'browser.db'),
          ], { stdio: 'inherit' });
          const [code] = await once(seed, 'close');
          if (code !== 0) throw new Error('管理员测试数据初始化失败，退出码 ' + code);
        },
        failNextRead: (path) => { failedRead = path; },
        async questions() {
          const login = await fetch(base + '/api/auth/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username: 'admin', password: 'chemai123' }),
          });
          const { data } = await login.json();
          const response = await fetch(base + '/api/questions', {
            headers: { Authorization: 'Bearer ' + data.access_token },
          });
          return (await response.json()).data;
        },
      });
    } finally {
      output.close();
      server.kill();
      await closed.catch(() => {});
      await rm(temp, { recursive: true });
    }
  },
});

export async function signIn(browser: Browser, username: string) {
  await browser.locator('input[id=username]').fill(username);
  await browser.locator('input[id=password]').fill('chemai123');
  await browser.locator('button[type=submit]').click();
}
