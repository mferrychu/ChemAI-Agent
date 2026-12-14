import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Link, useBeforeUnload, useBlocker } from 'react-router';
import { Alert, Button, Card, Modal, Space, Table, Tag } from 'antd';
import { AnswerField, examLayout, pageOptions, QuestionPreview, Resource, send, useResource } from './exam-ui.jsx';

const path = '/api/student/exams';
const statuses = {
  pending: ['待作答', 'gold'],
  in_progress: ['作答中', 'blue'],
  submitted: ['已交卷', 'orange'],
  graded: ['已判分', 'green'],
};

export default function StudentExams({ onFocusMode }) {
  const [page, setPage] = useState(1);
  const [active, setActive] = useState(null);
  const [work, setWork] = useState(null);
  const [result, setResult] = useState(null);
  const [answers, setAnswers] = useState({});
  const [error, setError] = useState('');
  const [receipt, setReceipt] = useState(null);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(0);
  const [confirmLeave, setConfirmLeave] = useState(false);
  const attempts = useResource(path + '?page=' + page);
  const answered = Object.values(answers).filter((answer) => answer.trim()).length;
  const count = work?.questions.length;
  const heading = useRef(null);

  const takingExam = work !== null;
  const waitingForReceipt = busy || receipt === 'unknown';
  const guardExit = takingExam && (answered > 0 || waitingForReceipt);
  const exit = useBlocker(({ currentLocation, nextLocation }) =>
    guardExit && currentLocation.pathname !== nextLocation.pathname);
  useBeforeUnload((event) => {
    if (!guardExit) return;
    event.preventDefault();
    event.returnValue = '';
  });

  useLayoutEffect(() => {
    onFocusMode?.(takingExam);
    return () => onFocusMode?.(false);
  }, [onFocusMode, takingExam]);

  useEffect(() => {
    if (active) heading.current?.focus();
  }, [active, work]);

  async function open(row) {
    setBusy(true);
    setError('');
    try {
      if (row.status === 'pending' || row.status === 'in_progress') {
        setWork(await send(path + '/' + row.id + '/start', 'POST'));
        setAnswers({});
      } else {
        setResult(await send(path + '/' + row.id + '/result', 'GET'));
      }
      setActive(row);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  function showResult(response) {
    setResult(response);
    setReceipt(null);
    setWork(null);
    attempts.reload();
  }

  async function checkReceipt() {
    try {
      const current = await send(path + '/' + active.id + '/result', 'GET');
      if (current.status === 'graded' || current.status === 'submitted') {
        showResult(current);
      } else {
        setReceipt('not_received');
      }
    } catch {
      setReceipt('unknown');
    }
  }

  async function queryReceipt() {
    setBusy(true);
    try {
      await checkReceipt();
    } finally {
      setBusy(false);
    }
  }

  async function submit(action) {
    setBusy(true);
    setConfirm(0);
    setReceipt(null);
    setError('');
    const url = path + '/' + active.id;
    try {
      showResult(await send(url + '/' + action, 'POST', action === 'submit' ? { answers } : undefined));
    } catch (failure) {
      if (action === 'submit') {
        await checkReceipt();
      } else {
        const current = await send(url + '/result', 'GET').catch(() => null);
        if (current?.status === 'graded') showResult(current);
        else setError(failure.message);
      }
    } finally {
      setBusy(false);
    }
  }

  function returnToList() {
    setConfirmLeave(false);
    setActive(null);
    setWork(null);
    setResult(null);
    setReceipt(null);
    setAnswers({});
    setError('');
    attempts.reload();
  }

  return <main style={examLayout}>
    <h1>考试</h1>
    {error && <Alert type="error" title={error} role="alert" />}
    {!active ? <Resource resource={attempts}>{({ items, total }) => (
      <Table rowKey="id" dataSource={items} locale={{ emptyText: '暂无考试' }}
        title={items.some(({ status }) => status === 'pending' || status === 'in_progress')
          ? () => <strong>待完成的考试优先显示</strong> : undefined}
        scroll={{ x: 'max-content' }}
        pagination={pageOptions(page, total, setPage)} columns={[
          { title: '试卷', dataIndex: 'name' },
          { title: '状态', dataIndex: 'status', render: (status) => <Tag color={statuses[status][1]}>{statuses[status][0]}</Tag> },
          { title: '操作', render: (_, row, index) => <Button disabled={busy}
            type={index === 0 && (row.status === 'pending' || row.status === 'in_progress') ? 'primary' : 'default'}
            onClick={() => open(row)}>
            {{ pending: '开始作答', in_progress: '继续作答', submitted: '查看结果', graded: '查看结果' }[row.status]}
          </Button> },
        ]} />
    )}</Resource> : <>
      <Button disabled={busy || receipt === 'unknown'} onClick={() => {
        if (work && answered) setConfirmLeave(true);
        else returnToList();
      }}>返回考试列表</Button>
      <Modal open={confirmLeave || exit.state === 'blocked'} title={exit.state === 'blocked' ? '离开作答' : '返回考试列表'}
        okText={exit.state === 'blocked' ? '确认离开' : '返回列表'} cancelText="继续作答"
        okButtonProps={{ disabled: waitingForReceipt }}
        onOk={() => {
          returnToList();
          if (exit.state === 'blocked') exit.proceed();
        }} onCancel={() => {
          setConfirmLeave(false);
          if (exit.state === 'blocked') exit.reset();
        }}>
        <p>{waitingForReceipt ? '请先确认交卷状态，再离开作答页面。' : '已填的未交答案会丢失。考试仍为作答中，可以从列表再次进入。'}</p>
      </Modal>
      <h2 ref={heading} tabIndex={-1}>{active.name}</h2>
      {work && <Space orientation="vertical" style={{ width: '100%' }}>
        <strong>已答 {answered} 道 / 共 {count} 道</strong>
        <Alert type="info" title="答案在交卷时统一提交，请不要刷新" />
        {work.questions.map((question, index) => {
          const id = work.question_ids[index];
          return <Card key={id} title={index + 1 + '. ' + question.stem}>
            <AnswerField index={index} question={question} value={answers[id] ?? ''}
              onChange={(value) => setAnswers((saved) => ({ ...saved, [id]: value }))} />
          </Card>;
        })}
        {receipt === 'unknown' && <Alert type="warning" title="交卷状态待确认"
          action={<Button loading={busy} onClick={queryReceipt}>再次查询</Button>} />}
        {receipt === 'not_received' && <Alert type="warning" title="答案尚未收下，可以再次交卷" />}
        <Button type="primary" loading={busy} disabled={receipt === 'unknown'} onClick={() => setConfirm(1)}>交卷</Button>
        <Modal open={Boolean(confirm)} title={confirm === 2 ? '确认交白卷' : '确认交卷'}
          okText={confirm === 2 ? '交白卷' : '确认交卷'} cancelText="继续作答" onCancel={() => setConfirm(0)}
          onOk={() => { if (confirm === 1 && !answered) setConfirm(2); else void submit('submit'); }}>
          <p>{confirm === 2 ? '所有题目均未作答，确定提交白卷？' : '还有 ' + (count - answered) + ' 题未答，交卷后无法修改。'}</p>
        </Modal>
      </Space>}
      {result?.status === 'submitted' && <Alert type="warning" title="已交卷，答案已收，判分没完成"
        action={<Button loading={busy} onClick={() => submit('retry-grading')}>重试判分</Button>} />}
      {result?.status === 'graded' && <Space orientation="vertical" style={{ width: '100%' }}>
        <h3>总分 {result.score.toFixed(1)}</h3>
        <Link to="/student/review?tab=mistakes">看错题</Link>
        {result.questions.map((question, index) => <Card key={index} title={
          <Space>{index + 1}. <Tag color={question.correct ? 'green' : 'red'}>{question.correct ? '答对' : '答错'}</Tag></Space>
        }>
          <QuestionPreview question={question} />
          <p>你的答案：{question.student_answer || '未作答'}</p>
          <p>标准答案：{question.answer}</p>
          <p>解析：{question.explanation || '暂无解析'}</p>
        </Card>)}
      </Space>}
    </>}
  </main>;
}
