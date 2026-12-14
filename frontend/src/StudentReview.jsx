import React, { useEffect, useState } from 'react';
import { Alert, Button, Card, Checkbox, Empty, List, Select, Space, Tabs } from 'antd';
import { useSearchParams } from 'react-router';
import { AnswerFeedback, AnswerField, examLayout, pageOptions, QuestionPreview, Resource, send, useResource } from './exam-ui.jsx';

const reviewPath = '/api/student/review';

function dueLabel(value) {
  const date = new Date(value);
  const today = new Date();
  const tomorrow = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);
  if (date.toDateString() === today.toDateString()) return '今天';
  if (date.toDateString() === tomorrow.toDateString()) return '明天';
  return date.toLocaleDateString('zh-CN', { month: 'long', day: 'numeric' });
}

export default function StudentReview({ onAskTutor }) {
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab') === 'mistakes' ? 'mistakes' : 'due';
  const [source, setSource] = useState('');
  const [queued, setQueued] = useState(false);
  const [page, setPage] = useState(1);
  const [questionId, setQuestionId] = useState(null);
  const [answer, setAnswer] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const list = useResource(questionId ? null : tab === 'due' ? reviewPath + '?page=' + page
    : '/api/student/mistakes?' + new URLSearchParams({ ...(source ? { source } : {}), queued, page }));
  const question = useResource(questionId && reviewPath + '/' + questionId);
  const pagination = pageOptions(page, list.data?.total, setPage);
  const lastPage = list.data ? Math.max(1, Math.ceil(list.data.total / pagination.pageSize)) : page;

  useEffect(() => {
    if (page > lastPage) setPage(lastPage);
  }, [page, lastPage]);

  function open(id) {
    setQuestionId(id);
    setAnswer('');
    setFeedback(null);
    setError('');
  }

  async function submit() {
    setBusy(true);
    setError('');
    try {
      setFeedback(await send(reviewPath + '/' + questionId, 'POST', { answer }));
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return <main style={examLayout}>
    <h1>复习</h1>
    {error && <Alert type="error" title={error} role="alert" />}
    {questionId ? <Space orientation="vertical" style={{ width: '100%' }}>
      <Button disabled={busy} onClick={() => { open(null); list.reload(); }}>返回复习列表</Button>
      <Resource resource={question}>{(item) => <Card title={item.stem}>
        {feedback ? <>
          <AnswerFeedback feedback={feedback} />
          <p>上次答案：{feedback.previous_answer ?? '暂无'}</p>
          {feedback.due_at && <p>下次到期：{dueLabel(feedback.due_at)}</p>}
          {feedback.level === 5 && <p>已完成复习排程</p>}
        </> : <Space orientation="vertical">
          <AnswerField question={item} value={answer} onChange={setAnswer} index={0} />
          <Button type="primary" loading={busy} onClick={submit}>提交答案</Button>
        </Space>}
      </Card>}</Resource>
    </Space> : <>
      <Tabs activeKey={tab} items={[{ key: 'due', label: '今日到期' }, { key: 'mistakes', label: '全部错题' }]}
        onChange={(key) => { setPage(1); setParams(key === 'mistakes' ? { tab: key } : {}); }} />
      {tab === 'mistakes' && <Space style={{ marginBottom: 16 }}>
        <Select aria-label="错题来源" value={source} onChange={(value) => { setSource(value); setPage(1); }}
          options={[{ value: '', label: '所有来源' }, { value: 'exam', label: '考试' }, { value: 'review', label: '复习' }, { value: 'practice', label: '练习' }]} />
        <Checkbox checked={queued} onChange={(event) => { setQueued(event.target.checked); setPage(1); }}>仅看在队</Checkbox>
      </Space>}
      <Resource resource={page > lastPage ? {} : list}>{(data) => tab === 'due'
        ? <List dataSource={data.items} pagination={pagination}
            locale={{ emptyText: <Empty description="今天没有要复习的"><Button onClick={() => setParams({ tab: 'mistakes' })}>看全部错题</Button></Empty> }}
            renderItem={(item) => <List.Item actions={[<Button key="review" onClick={() => open(item.question_id)}>开始复习</Button>]}>
              <List.Item.Meta title={item.stem} description={dueLabel(item.due_at) + '到期 · 第 ' + item.level + ' 级'} />
            </List.Item>} />
        : <List dataSource={data.items} pagination={pagination}
            locale={{ emptyText: <Empty description="没有符合条件的错题" /> }}
            renderItem={(item) => <List.Item actions={[<Button key="redo" onClick={() => open(item.question_id)}>重做</Button>,
              <Button key="chat" type="link" onClick={() => onAskTutor({
                scene: 'mistake', question: '第 ' + item.question_id + ' 题我为什么错？',
              })}>问助教</Button>]}>
              <div><QuestionPreview question={item} />
                <p>{item.source.type === 'exam' ? item.source.paper_name : { review: '复习', practice: '练习' }[item.source.type]} · {new Date(item.source.submitted_at).toLocaleString('zh-CN')}</p>
                <p>你的答案：{item.student_answer || '未作答'} · 标准答案：{item.answer}</p>
                <p>解析：{item.explanation || '暂无解析'}</p>
              </div>
            </List.Item>} />}</Resource>
    </>}
  </main>;
}
