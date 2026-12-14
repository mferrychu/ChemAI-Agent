import { expect } from 'e2e';
import { signIn, test } from './support/browser-backend.js';

test('teacher and student complete the learning loop from questions to class and personal reports', async ({ app, browser, backend }) => {
  await app.open('/teacher/questions');
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  const button = (name: string) => body.getByRole('button', { name: new RegExp('^' + [...name].join('\\s*') + '$') });
  await expect(body.getByRole('heading', { name: '题库管理' })).toBeVisible();
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const send = (url, method, body?) => request(url, { method, body: body === undefined ? undefined : JSON.stringify(body) });
    const questionIds: number[] = [];
    for (const stem of ['里程碑第一题', '里程碑第二题', '里程碑第三题']) {
      const item = await send('/api/questions', 'POST', {
        stem, type: 'single', options: ['发生电子转移', '只有物理变化'], answer: 'A', difficulty: 2, explanation: '价态变化伴随电子转移',
      });
      await send('/api/questions/' + item.id + '/status', 'PATCH', { status: 'approved' });
      await send('/api/questions/' + item.id + '/classification', 'PUT', { links: [{ knowledge_point_id: 1 }] });
      questionIds.push(item.id);
    }
    for (const [name, ids] of [['里程碑历史卷', [1]], ['里程碑周测', questionIds]] as const) {
      const paper = await send('/api/teacher/exams', 'POST', { name });
      const url = '/api/teacher/exams/' + paper.id;
      for (const id of ids) await send(url + '/questions/' + id, 'PUT');
      await send(url + '/classes/1/publication', 'POST');
    }
  });
  await button('退出登录').click();
  await signIn(browser, 'student01');
  await body.getByRole('link', { name: '报告' }).click();
  await expect(body.getByText('还没有学习记录')).toBeVisible();
  await body.getByRole('link', { name: '考试' }).click();
  const start = (name: string) => browser.locator('tbody tr').filter({ hasText: name }).getByRole('button', { name: '开始作答' }).click();

  await start('里程碑历史卷');
  await body.getByText('A. NaCl', { exact: true }).click();
  await button('交卷').click();
  await button('确认交卷').click();
  await expect(body.getByText('总分 100.0')).toBeVisible();
  await button('返回考试列表').click();
  await start('里程碑周测');
  for (let index = 0; index < 3; index += 1) {
    await body.getByText('B. 只有物理变化', { exact: true }).nth(index).click();
  }
  await button('交卷').click();
  await button('确认交卷').click();
  await expect(body.getByText('总分 0.0')).toBeVisible();
  await body.getByRole('link', { name: '看错题' }).click();
  await expect(body.getByRole('button', { name: /重\s*做/ })).toHaveCount(3);

  await backend.setOffset(86400);
  await body.getByRole('tab', { name: '今日到期' }).click();
  await expect(body.getByRole('button', { name: '开始复习' })).toHaveCount(3);
  await body.getByRole('button', { name: '开始复习' }).first().click();
  await body.getByText('A. 发生电子转移', { exact: true }).click();
  await button('提交答案').click();
  await expect(body.getByText('答对', { exact: true })).toBeVisible();

  await body.getByRole('link', { name: '练习' }).click();
  for (let count = 0; count < 2; count += 1) {
    await body.getByRole('radio', { name: /^A\./ }).click();
    await button('提交答案').click();
    await expect(body.getByText('答对', { exact: true })).toBeVisible();
    await button('下一题').click();
  }
  await expect(body.getByLabel('目标难度 3')).toBeVisible();
  await body.getByRole('link', { name: '报告' }).click();
  await expect(body.getByText('氧化还原 · 50.0%')).toBeVisible();
  await expect(body.getByText('2 道待复习题')).toBeVisible();
  await expect(body.getByText('最近一次：里程碑周测 · 0.0 分')).toBeVisible();
  await expect(browser.locator('.recharts-line')).toBeVisible();

  await button('退出登录').click();
  await signIn(browser, 'teacher01');
  await body.getByRole('link', { name: '组卷' }).click();
  await browser.locator('.workspace-module-rows article').filter({ hasText: '里程碑周测' }).getByRole('button', { name: '打开试卷' }).click();
  await body.getByRole('link', { name: '看结果' }).click();
  await expect(body.getByText('里程碑周测', { exact: true })).toBeVisible();
  await expect(body.getByText('还没开始', { exact: true })).toBeVisible();
  await expect(browser.locator('tbody tr').filter({ hasText: '学生二' })).toContainText('待作答');
  await expect(browser.locator('tbody tr').filter({ hasText: '里程碑第一题' })).toContainText('0.0%');
  await body.getByRole('combobox', { name: '考试' }).click();
  await body.getByText('里程碑历史卷', { exact: true }).last().click();
  await expect(browser.locator('tbody tr').filter({ hasText: '属于电解质' })).toContainText('100.0%');
  await body.getByRole('tab', { name: '按知识点' }).click();
  await expect(body.getByRole('meter').first()).toBeVisible();
  await body.getByRole('link', { name: '学生一' }).click();
  await expect(body.getByRole('heading', { name: '学情报告' })).toBeVisible();
  await expect(body.getByText('学生一 · 高一（1）班')).toBeVisible();
  await expect(body.getByRole('table')).toContainText('里程碑周测');
  await expect(body.getByText('氧化还原 · 75.0%')).toBeVisible();
  await expect(body.getByText('25.0%', { exact: true })).toBeVisible();
  await expect(body.getByText('2 道', { exact: true })).toBeVisible();
  await expect(body.getByText('最近一次：里程碑周测 · 0.0 分')).toBeVisible();
  await body.getByRole('link', { name: '返回班级报告' }).click();
  await expect(body.getByRole('tab', { name: '按知识点' })).toHaveAttribute('aria-selected', 'true');
  await body.getByRole('link', { name: '学生二' }).click();
  await expect(body.getByText('还没有足够的作答记录')).toBeVisible();
  await expect(body.getByText('0 道', { exact: true })).toBeVisible();
  await expect(body.getByText('还没有已判分成绩')).toBeVisible();
  await app.open('/student/report?classId=1&studentId=1');
  await expect(body.getByRole('alert').filter({ hasText: '只能查看当前班级学生的学情' })).toBeVisible();
});

test('class report shows a received exam without treating ungraded work as zero', async ({ app, browser, backend }) => {
  await app.open('/teacher/questions');
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  await expect(body.getByRole('heading', { name: '题库管理' })).toBeVisible();
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const paper = await request('/api/teacher/exams', { method: 'POST', body: JSON.stringify({ name: '待补判考试' }) });
    const url = '/api/teacher/exams/' + paper.id;
    await request(url + '/questions/1', { method: 'PUT' });
    await request(url + '/classes/1/publication', { method: 'POST' });
  });
  await body.getByRole('button', { name: '退出登录' }).click();
  await signIn(browser, 'student01');
  await expect(body.getByRole('link', { name: '考试' })).toBeVisible();
  await backend.failNextGrading();
  await browser.evaluate(async () => {
    const { request } = await import('/src/api.js');
    const { items } = await request('/api/student/exams');
    const url = '/api/student/exams/' + items[0].id;
    await request(url + '/start', { method: 'POST' });
    await request(url + '/submit', { method: 'POST', body: JSON.stringify({ answers: { 1: 'B' } }) }).catch(() => {});
  });
  await body.getByRole('link', { name: '报告' }).click();
  await expect(body.getByText('还没有已判分成绩')).toBeVisible();
  await expect(body.getByText('还没有学习记录', { exact: true })).toHaveCount(0);
  await body.getByRole('button', { name: '退出登录' }).click();
  await signIn(browser, 'teacher01');
  await body.getByRole('link', { name: '班级报告' }).click();
  await expect(body.getByText('待补判考试', { exact: true })).toBeVisible();
  await expect(body.getByText('还没有已判分作答')).toBeVisible();
  await expect(browser.locator('.workspace-metrics > div').filter({ hasText: '已交卷' })).toContainText('1');
  await body.getByRole('tab', { name: '按知识点' }).click();
  await expect(body.getByText('未有已判分成绩', { exact: true })).toHaveCount(2);
});


test('teacher pages class data and returns to the same student page', async ({ app, browser, backend }) => {
  await backend.seedReportScenario();
  await app.open('/teacher/class');
  await signIn(browser, 'teacher01');
  const body = browser.locator('body');
  const page = (label: string, index: number) =>
    browser.locator('nav[aria-label="' + label + '分页"] .ant-pagination-item-' + index);
  const requested = (key: string, value: string, classroom = 1) =>
    backend.exchanges.some(({ path, search, status }) => path === '/api/teacher/classes/' + classroom + '/report'
      && status === 200 && new URLSearchParams(search).get(key) === value);

  await expect(body.getByText('分页考试21', { exact: true })).toBeVisible();
  await page('作答状态', 2).click();
  await expect(browser.locator('tbody tr').filter({ hasText: '报告学生20' })).toContainText('已判分');
  expect(requested('participants_page', '2')).toBe(true);
  await page('逐题正确率', 2).click();
  await expect(browser.locator('tbody tr').filter({ hasText: '报告题21' })).toContainText('4.5%');
  expect(requested('questions_page', '2')).toBe(true);

  await page('考试选项', 2).click();
  await body.getByRole('combobox', { name: '考试' }).click();
  await body.getByText('分页考试01', { exact: true }).click();
  await expect(body.getByText('还没有已判分作答')).toBeVisible();
  expect(requested('exams_page', '2')).toBe(true);
  expect(backend.exchanges.some(({ path, search }) => {
    const query = new URLSearchParams(search);
    return path === '/api/teacher/classes/1/report' && query.has('paper_id')
      && query.get('exams_page') === '2' && query.get('questions_page') === '1'
      && query.get('participants_page') === '1';
  })).toBe(true);

  await body.getByRole('tab', { name: '按知识点' }).click();
  await page('知识点错误率', 2).click();
  await expect(body.getByText('分页知识点21', { exact: true })).toBeVisible();
  expect(requested('points_page', '2')).toBe(true);
  await page('学生摘要', 2).click();
  const student = body.getByRole('link', { name: '报告学生19' });
  await expect(student).toBeVisible();
  await expect(body.getByText('报告学生20（已转班）')).toBeVisible();
  expect(requested('students_page', '2')).toBe(true);
  await student.click();
  await expect(body.getByText('报告学生19 · 高一（1）班')).toBeVisible();
  await body.getByRole('link', { name: '返回班级报告' }).click();
  await expect(student).toBeVisible();
  await expect(body.getByRole('tab', { name: '按知识点' })).toHaveAttribute('aria-selected', 'true');
  await expect(body.getByText('分页考试01', { exact: true })).toBeVisible();

  await body.getByRole('combobox', { name: '班级' }).click();
  await body.getByText('报告测试二班', { exact: true }).click();
  await expect(body.getByText('还没有考试记录。', { exact: false })).toBeVisible();
  expect(requested('students_page', '1', 2)).toBe(true);
  expect(requested('exams_page', '1', 2)).toBe(true);
});
