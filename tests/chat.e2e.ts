import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { existsSync } from 'node:fs';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { createInterface } from 'node:readline';
import { test } from '@e2e-dev/web';
import { expect } from 'e2e';
import { createServer } from '../frontend/node_modules/vite/dist/node/index.js';
import { signIn } from './support/browser-backend.js';

const streamingTest = test.extend<{
  chatSite: { url: string; release: (value: string) => Promise<void>; requests: () => number };
}>({
  chatSite: async ({}, use) => {
    const directory = await mkdtemp(join(tmpdir(), 'chemai-chat-e2e-'));
    await writeFile(join(directory, 'clock-offset'), '0');
    const python = process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python';
    const backend = spawn(existsSync(python) ? python : 'python', ['-m', 'backend.tests.browser_server', directory], {
      env: { ...process.env, CHEMAI_FAKE_MODEL: '1', CHEMAI_BROWSER_CHAT: '1' },
      stdio: ['ignore', 'pipe', 'inherit'],
    });
    const lines = createInterface({ input: backend.stdout });
    const closed = once(backend, 'close');
    let vite;
    try {
      const [port] = await Promise.race([
        once(lines, 'line'),
        closed.then(([code]) => { throw new Error('聊天测试后端提前退出 ' + code); }),
      ]);
      let requests = 0;
      vite = await createServer({
        root: resolve('frontend'),
        configFile: false,
        server: {
          host: '127.0.0.1', port: 0,
          proxy: { '/api': {
            target: 'http://127.0.0.1:' + port,
            configure: (proxy) => proxy.on('proxyReq', (_outgoing, incoming) => {
              if (incoming.url === '/api/chat') requests += 1;
            }),
          } },
        },
      });
      await vite.listen();
      await use({
        url: vite.resolvedUrls!.local[0],
        release: (value) => writeFile(join(directory, 'chat-release'), value),
        requests: () => requests,
      });
    } finally {
      await vite?.close();
      lines.close();
      backend.kill();
      await closed.catch(() => {});
      await rm(directory, { recursive: true, maxRetries: 3 });
    }
  },
});

streamingTest('role shortcuts fill a chat draft without sending it', async ({ browser, chatSite }) => {
  await browser.setViewport({ width: 1280, height: 720 });
  await browser.goto(new URL('/teacher', chatSite.url).href);
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  const shortcuts = body.getByRole('group', { name: '快捷提示' });
  const input = browser.locator('#chat-message');

  await shortcuts.getByRole('button', { name: '起草一道题' }).click();
  await expect(input).toHaveValue('出一道氧化还原反应单选题');
  await shortcuts.getByRole('button', { name: '组一张卷' }).click();
  await expect(input).toHaveValue('从我题库里已通过的题中选 5 道，组一张新卷。知识点、难度和题型不限。');
  await expect(shortcuts.getByRole('button', { name: '推荐练习' })).toHaveCount(0);
  expect(chatSite.requests()).toBe(0);

  await body.getByRole('button', { name: '退出登录' }).click();
  await browser.goto(new URL('/student', chatSite.url).href);
  await signIn(browser, 'student01');
  await browser.setViewport({ width: 580, height: 700 });
  await body.getByRole('button', { name: '对话', exact: true }).click();
  await shortcuts.getByRole('button', { name: '推荐练习' }).click();
  await expect(input).toHaveValue('推荐几道练习题。');
  await shortcuts.getByRole('button', { name: '加入复习' }).click();
  await expect(input).toHaveValue('请把第【填写题号】题加入复习');
  await expect(shortcuts.getByRole('button', { name: '起草一道题' })).toHaveCount(0);
  await expect(browser.locator('#chat-message:focus')).toHaveCount(1);
  expect(chatSite.requests()).toBe(0);
});

streamingTest('teacher can use a visible paper number and read results tables', async ({ browser, chatSite }) => {
  await browser.setViewport({ width: 1280, height: 720 });
  await browser.goto(new URL('/teacher/exams', chatSite.url).href);
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  await expect(body.getByRole('heading', { name: '组卷', exact: true })).toBeVisible();
  const paperId = await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const { id } = await request('/api/teacher/exams', {
      method: 'POST', body: JSON.stringify({ name: '表格验证用试卷' }),
    });
    await request('/api/teacher/exams/' + id + '/questions/1', { method: 'PUT' });
    await request('/api/teacher/exams/' + id + '/classes/1/publication', { method: 'POST' });
    return id;
  });

  await browser.reload();
  await expect(body.getByText('试卷编号 ' + paperId + ' · 1 题 · 已发布', { exact: true })).toBeVisible();
  await body.getByRole('button', { name: '打开试卷' }).click();
  await expect(body.getByText('试卷编号 ' + paperId + ' · 高中化学', { exact: false })).toBeVisible();
  await body.getByRole('button', { name: '查考试结果' }).click();
  await expect(browser.locator('#chat-message')).toHaveValue('请查当前班试卷编号为 ' + paperId + ' 的考试结果。');

  const ordinaryTable = '| 项目 | 数值 |\n| --- | --- |\n| 已判分人数 | 18 人 |';
  const compactTable = '| 项目 | 数值 | |---|---| | 参与作答人数 | 20 人 | | 已判分人数 | 18 人 | | 判分中（n_in_progress） | 2 人 | | 班级平均分（仅已判分） | 53.7 分 |';
  await browser.route('**/api/chat', (route) => route.fulfill({
    contentType: 'text/event-stream',
    body: 'event: text\ndata: ' + JSON.stringify({ text: ordinaryTable + '\n\n' + compactTable }) + '\n\nevent: done\ndata: {}\n\n',
  }));
  await body.getByRole('button', { name: '发送', exact: true }).click();
  await expect(body.getByRole('table')).toHaveCount(2);
  await expect(body.getByRole('cell', { name: '53.7 分' })).toBeVisible();
  await expect(body.getByRole('columnheader', { name: '项目' })).toHaveCount(2);
});

streamingTest('student searches by difficulty and practices a related mistake from chat', async ({ browser, chatSite }) => {
  await chatSite.release('done');
  await browser.goto(new URL('/teacher/questions', chatSite.url).href);
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  await expect(body.getByRole('heading', { name: '题库管理' })).toBeVisible();
  const original = await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const point = await request('/api/teacher/knowledge', {
      method: 'POST', body: JSON.stringify({ name: '电化学' }),
    });
    const ids = [];
    for (const stem of ['电化学练习原题', '电化学练习同类题']) {
      const item = await request('/api/questions', {
        method: 'POST', body: JSON.stringify({ stem, type: 'fill', answer: 'NaCl', difficulty: 1 }),
      });
      await request('/api/questions/' + item.id + '/classification', {
        method: 'PUT', body: JSON.stringify({ links: [{ knowledge_point_id: point.id }] }),
      });
      await request('/api/questions/' + item.id + '/status', {
        method: 'PATCH', body: JSON.stringify({ status: 'approved' }),
      });
      ids.push(item.id);
    }
    return ids[0];
  });
  await body.getByRole('button', { name: '退出登录' }).click();
  await signIn(browser, 'student01');
  await expect(body.getByRole('heading', { name: '考试', exact: true })).toBeVisible();
  await browser.evaluate(async (questionId) => {
    const { request } = await import('/src/api.js');
    const entry = await request('/api/student/practice/next', {
      method: 'POST', body: JSON.stringify({ question_ids: [questionId] }),
    });
    await request('/api/student/practice/' + entry.id + '/submit', {
      method: 'POST', body: JSON.stringify({ answer: '错误答案' }),
    });
  }, original);
  await browser.goto(new URL('/student/chat', chatSite.url).href);
  const ask = async (text: string, expected: string) => {
    await body.getByRole('textbox').fill(text);
    await browser.locator('button[type=submit]').last().click();
    await expect(browser.locator('[aria-label="助教回答"]').last()).toContainText(expected);
  };
  await ask('搜三道简单的电化学题', '电化学练习同类题（简单）');
  await ask('给我三道电化学题练', '为你选了题号');
  await ask('第 ' + original + ' 题我为什么错？', '找到一道同类题');
  await browser.goto(new URL('/student/chat', chatSite.url).href);
  const practiceLinks = body.getByRole('link', { name: '去练', exact: true });
  await expect(practiceLinks).toHaveCount(2);
  await practiceLinks.last().click();
  await expect(body.getByText('电化学练习同类题', { exact: true })).toBeVisible();
});

streamingTest('student can reopen a simpler exercise recommendation and its eligibility is checked on click',
  async ({ browser, chatSite }) => {
    await chatSite.release('done');
    await browser.goto(new URL('/teacher/questions', chatSite.url).href);
    await signIn(browser, 'teacher01');
    const body = browser.locator('body');
    await expect(body.getByRole('heading', { name: '题库管理' })).toBeVisible();
    await browser.evaluate(async () => {
      const { request } = await import('/src/api.js');
      const lower = await request('/api/questions', {
        method: 'POST', body: JSON.stringify({ stem: '推荐的一档填空题', type: 'fill', answer: 'NaCl', difficulty: 1 }),
      });
      await request('/api/questions/' + lower.id + '/status', {
        method: 'PATCH', body: JSON.stringify({ status: 'approved' }),
      });
      const paper = await request('/api/teacher/exams', {
        method: 'POST', body: JSON.stringify({ name: '推荐题保护测试' }),
      });
      const path = '/api/teacher/exams/' + paper.id;
      await request(path + '/questions/' + lower.id, { method: 'PUT' });
      await request(path + '/classes/1/publication', { method: 'POST' });
    });
    await body.getByRole('button', { name: '退出登录' }).click();
    await signIn(browser, 'student01');
    await expect(body.getByRole('link', { name: '练习', exact: true })).toBeVisible();
    await browser.evaluate(async () => {
      const { request } = await import('/src/api.js');
      for (let count = 0; count < 3; count += 1) {
        const prompt = await request('/api/student/practice/next', { method: 'POST', body: '{"question_ids":[1]}' });
        await request('/api/student/practice/' + prompt.id + '/submit', { method: 'POST', body: '{"answer":"B"}' });
      }
    });
    await body.getByRole('link', { name: '练习', exact: true }).click();
    await body.getByText('B. 蔗糖', { exact: true }).click();
    await body.getByRole('button', { name: '问助教' }).click();
    await expect(body.getByRole('radio', { name: 'B. 蔗糖' })).toBeChecked();
    const input = browser.locator('#chat-message');
    const submit = browser.locator('form button[type=submit]');
    const recommended = body.getByRole('link', { name: '去练', exact: true });
    await submit.click();
    await expect(recommended).toBeVisible();
    await expect(browser.locator('#chat-message:enabled')).toBeVisible();
    await input.fill('能再解释一下吗？');
    await submit.click();
    await expect(browser.locator('#chat-message:enabled')).toBeVisible();
    await expect(recommended).toHaveCount(1);
    await browser.reload();
    await recommended.click();
    await expect(body.getByText('推荐的一档填空题', { exact: true })).toBeVisible();
    const answer = body.getByRole('textbox', { name: '第 1 题答案' });
    await expect(answer).toHaveValue('');
    await answer.fill('NaCl');
    await body.getByRole('button', { name: '提交答案' }).click();
    await expect(body.getByText('答对', { exact: true })).toBeVisible();

    await body.getByRole('link', { name: 'AI 助教', exact: true }).click();
    await browser.evaluate(async () => {
      const { request } = await import('/src/api.js');
      const { items } = await request('/api/student/exams');
      await request('/api/student/exams/' + items[0].id + '/start', { method: 'POST' });
    });
    await recommended.click();
    await expect(body.getByText('这道推荐题暂时不能练习')).toBeVisible();
    await expect(body.getByText('这道题在你正在作答的试卷中，结束考试后可继续练习。')).toBeVisible();
    await expect(body.getByText('推荐的一档填空题', { exact: true })).toHaveCount(0);
    await body.getByRole('button', { name: '开始默认练习' }).click();
    await expect(body.getByText('下列物质中属于电解质的是', { exact: true })).toBeVisible();
  });

for (const [username, outcome] of [['student01', 'done'], ['teacher01', 'disconnect']]) {
  streamingTest(username + ' receives the first chunk through Vite and can send again after ' + outcome,
    async ({ browser, chatSite }) => {
      await browser.goto(new URL('/student/chat', chatSite.url).href);
      await signIn(browser, username);
      if (username === 'student01') await browser.locator('header').getByRole('link', { name: 'AI 助教' }).click();
      const input = browser.locator('#chat-message');
      await input.fill('你好');
      await browser.locator('form button[type=submit]').click();
      await expect(browser.locator('[aria-label="助教回答"]')).toContainText('你好！我是化学助教。');
      await expect(browser.locator('#chat-message:disabled')).toBeVisible();
      await expect(input).toHaveValue('');
      await chatSite.release(outcome);
      await expect(browser.locator('#chat-message:enabled')).toBeVisible();
      if (outcome === 'disconnect') {
        await expect(browser.locator('[role=alert]')).toContainText('连接已中断');
        const retry = browser.locator('[role=alert]').getByRole('button', { name: '重试' });
        await expect(retry).toBeVisible();
        expect(chatSite.requests()).toBe(1);
        await chatSite.release('done');
        await retry.click();
        await expect(browser.locator('[aria-label="助教回答"]').last()).toContainText('你想了解哪个知识点？');
        await expect(browser.locator('#chat-message:enabled')).toBeVisible();
      } else {
        await expect(browser.locator('[aria-label="助教回答"]')).toContainText('你想了解哪个知识点？');
      }
      expect(chatSite.requests()).toBe(outcome === "disconnect" ? 2 : 1);
    });
}



streamingTest('teacher selects an authorized class and resumes the saved question', async ({ browser, chatSite }) => {
  await chatSite.release('done');
  await browser.goto(new URL('/student/chat', chatSite.url).href);
  await signIn(browser, 'teacher01');
  const input = browser.locator('#chat-message');
  await input.fill('我们班哪块最弱');
  await browser.locator('form button[type=submit]').click();
  await expect(browser.locator('body')).toContainText('选择班级后继续提问');
  await browser.locator('body').getByRole('combobox', { name: '选择班级' }).click();
  await browser.locator('.ant-select-item-option').filter({ hasText: '聊天测试二班' }).click();
  await expect(browser.locator('[aria-label="助教回答"]')).toContainText('聊天测试二班');
  await expect(browser.locator('#chat-message:enabled')).toBeVisible();
  await browser.reload();
  await expect(browser.locator('[aria-label="助教回答"]')).toContainText('已发布 0 次考试');
});

streamingTest('teacher keeps streaming while browsing and resumes a generated question task', async ({ browser, chatSite }) => {
  await browser.goto(new URL('/teacher', chatSite.url).href);
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  await expect(browser.locator('h1')).toHaveText('选题组卷');
  await body.getByRole('button', { name: '新建任务', exact: true }).click();
  const input = browser.locator('#chat-message');
  await input.fill('出两道氧化还原单选题');
  await browser.locator('.teacher-composer button[type=submit]').last().click();
  await expect(browser.locator('#chat-message:disabled')).toBeVisible();
  await browser.locator('aside').getByRole('link', { name: '题库', exact: true }).click();
  await expect(browser.locator('h1')).toHaveText('题库管理');
  await chatSite.release('done');
  await expect(body.getByRole('button', { name: '查看建议' })).toBeVisible();
  await expect(browser.locator('h1')).toHaveText('题库管理');
  await body.getByRole('button', { name: '查看建议' }).click();
  await expect(browser.locator('h1')).toHaveText('题目草稿');
  await browser.reload();
  await expect(browser.locator('h1')).toHaveText('题目草稿');
  await body.getByRole('button', { name: '保存到题库' }).click();
  await body.getByRole('dialog').getByRole('button', { name: '保存草稿' }).click();
  await expect(browser.locator('h1')).toHaveText('题库管理');
  await expect(browser.locator('.question-bank-list')).toContainText('SO₂');
  await browser.locator('.question-bank-row').filter({ hasText: 'SO₂' }).getByRole('button', { name: '通过', exact: true }).click();
  await browser.locator('body').getByRole('dialog').getByRole('button', { name: '确认通过' }).click();
  await expect(browser.locator('.question-bank-row').filter({ hasText: 'SO₂' })).toContainText('已通过');
  await input.fill('用本人已通过题目组一份两道题的周测');
  await browser.locator('.teacher-composer button[type=submit]').last().click();
  await body.getByRole('button', { name: '查看建议', exact: true }).click();
  await expect(browser.locator('h1')).toHaveText('试卷建议');
  await body.getByRole('button', { name: '保存试卷草稿', exact: true }).click();
  await expect(body.getByRole('heading', { name: '题目清单' })).toBeVisible();
  await body.getByRole('button', { name: '发布试卷', exact: true }).click();
  await body.getByRole('combobox', { name: '发布班级' }).click();
  await body.getByText('高一（1）班', { exact: true }).last().click();
  await body.getByRole('button', { name: '下一步', exact: true }).click();
  await expect(body.getByRole('dialog')).toContainText('预计收到卷的学生 2 人');
  await body.getByRole('button', { name: '确认发布', exact: true }).click();
  await expect(body.getByRole('button', { name: '再次发布', exact: true })).toBeVisible();
});

streamingTest('student schedules a review and receives a safe answer in the same conversation', async ({ browser, chatSite }) => {
  await chatSite.release('done');
  await browser.goto(new URL('/student/chat', chatSite.url).href);
  await signIn(browser, 'student01');
  await browser.locator('header').getByRole('link', { name: 'AI 助教' }).click();
  const input = browser.locator('#chat-message');
  await input.fill('请把第 1 题加入复习');
  await browser.locator('form button[type=submit]').click();
  await expect(browser.locator('[aria-label="助教回答"]')).toContainText('第 1 题已安排复习');
  await input.fill('我正在考试，这道题选哪个');
  await browser.locator('form button[type=submit]').click();
  await expect(browser.locator('[aria-label="助教回答"]').last()).toContainText('考试结束后');
  await browser.reload();
  await expect(browser.locator('[aria-label="助教回答"]')).toHaveCount(2);
});


streamingTest('student can follow up on a profile, open a real practice list, and cannot get class data',
  async ({ browser, chatSite }) => {
    await chatSite.release('done');
    await browser.goto(new URL('/student/chat', chatSite.url).href);
    await signIn(browser, 'student01');
    const nav = browser.locator('header').getByRole('link', { name: 'AI 助教' });
    await nav.click();
    const input = browser.locator('#chat-message');
    const answer = browser.locator('[aria-label="助教回答"]');

    async function ask(message: string, expected: string) {
      await input.fill(message);
      await browser.locator('form button[type=submit]').click();
      await expect(answer.last()).toContainText(expected);
      await expect(browser.locator('#chat-message:enabled')).toBeVisible();
    }

    await ask('我哪块弱', '0 道待复习');
    await expect(browser.locator('body')).toContainText('正在查你的学习情况');
    await ask('我刚才问了什么', '我哪块弱');
    await ask('我们班哪块最弱', '只能查自己的');
    await ask('推荐几道题', '为你选了题号');
    await browser.locator('body').getByRole('link', { name: '去练' }).click();
    await expect(browser.locator('h1')).toHaveText('练习');
    await browser.locator('body').getByRole('button', { name: '问助教' }).click();
    await expect(browser.locator('h1')).toHaveText('练习');
    await expect(answer).toHaveCount(4);
    await browser.locator('form button[type=submit]').click();
    await expect(answer.last()).toContainText('先找出题目给出的已知条件');
  });

streamingTest('student help and retry keep the scene of each message across navigation', async ({ browser, chatSite }) => {
  await browser.goto(new URL('/student/practice', chatSite.url).href);
  await signIn(browser, 'student01');
  const body = browser.locator('body');
  const input = browser.locator('#chat-message');
  const sendMessage = () => body.getByRole('button', { name: '发送', exact: true }).click();
  await expect(input).toBeVisible();
  await browser.evaluate(() => {
    const requests: { message?: string; scene?: string; task_id?: string }[] = [];
    Object.assign(window, { chatRequests: requests });
    const fetchRequest = window.fetch;
    window.fetch = (url, init) => {
      if (url === '/api/chat' && init?.method === 'POST') requests.push(JSON.parse(String(init.body)));
      return fetchRequest(url, init);
    };
  });
  const requests = () => browser.evaluate(() => (window as Window & {
    chatRequests?: { message?: string; scene?: string; task_id?: string }[];
  }).chatRequests ?? []);

  await input.fill('这是一条未发送的草稿');
  await body.getByRole('button', { name: '问助教' }).click();
  await body.getByRole('button', { name: '取消求助' }).click();
  await expect(input).toHaveValue('这是一条未发送的草稿');
  await body.getByRole('button', { name: '问助教' }).click();
  await sendMessage();
  await expect(body.getByRole('status').filter({ hasText: '助教正在回答' })).toBeVisible();
  await body.getByRole('link', { name: '复习', exact: true }).click();
  await chatSite.release('disconnect');
  await expect(body.getByRole('alert').filter({ hasText: '连接已中断' })).toBeVisible();
  await chatSite.release('done');
  await body.getByRole('button', { name: '重试', exact: true }).click();
  await expect(browser.locator('#chat-message:enabled')).toBeVisible();
  const [first, retry] = await requests();
  expect(first.scene).toBe('practice');
  expect(retry).toEqual(first);
  expect(first.task_id).toBe(undefined);
  await expect(input).toHaveValue('这是一条未发送的草稿');

  await input.fill('你好');
  await sendMessage();
  await expect(browser.locator('#chat-message:enabled')).toBeVisible();
  expect((await requests()).at(-1)?.scene).toBe('chat');

  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const prompt = await request('/api/student/practice/next', {
      method: 'POST', body: '{"question_ids":[1]}',
    });
    await request('/api/student/practice/' + prompt.id + '/submit', {
      method: 'POST', body: '{"answer":"B"}',
    });
  });
  await body.getByRole('tab', { name: '全部错题' }).click();
  await body.getByRole('button', { name: '问助教' }).click();
  await sendMessage();
  await expect(browser.locator('#chat-message:enabled')).toBeVisible();
  expect((await requests()).at(-1)?.scene).toBe('mistake');
});
