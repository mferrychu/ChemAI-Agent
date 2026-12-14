import React, { useEffect, useRef, useState } from 'react';
import { Alert, Button, Card, Empty, Space, Spin, Tag } from 'antd';
import { Link, useLocation, useNavigate } from 'react-router';
import { AnswerFeedback, AnswerField, examLayout, send } from './exam-ui.jsx';

const path = '/api/student/practice';

export default function StudentPractice({ onAskTutor }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [questionIds, setQuestionIds] = useState(() => location.state?.questionIds ?? null);
  const [recommended, setRecommended] = useState(() => location.state?.recommended === true);
  const [prompt, setPrompt] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const [answer, setAnswer] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [issueError, setIssueError] = useState('');
  const [submitError, setSubmitError] = useState('');
  const [advance, setAdvance] = useState(0);
  const [stale, setStale] = useState(false);
  const generation = useRef(0);

  useEffect(() => {
    const incoming = location.state?.questionIds;
    if (!incoming) return;
    if (incoming !== questionIds) {
      generation.current += 1;
      setQuestionIds(incoming);
      setRecommended(location.state.recommended === true);
      setPrompt(null);
      setFeedback(null);
      setAnswer('');
      setIssueError('');
      setSubmitError('');
      setLoading(true);
      setSaving(false);
      setStale(false);
    }
    navigate(location.pathname + location.search + location.hash, { replace: true, state: null });
  }, [location, navigate, questionIds]);

  useEffect(() => {
    let active = true;
    send(path + '/next', 'POST', { question_ids: questionIds, recommended }).then(
      (item) => { if (active) { setPrompt(item); setLoading(false); } },
      (error) => { if (active) { setIssueError(error.message); setLoading(false); } },
    );
    return () => { active = false; };
  }, [advance, questionIds, recommended]);

  function next({ skip = false, reset = false } = {}) {
    if (reset) {
      setQuestionIds(null);
      setRecommended(false);
    } else if (skip && questionIds && prompt?.index != null) {
      setQuestionIds(questionIds.slice(prompt.index + 1));
      setRecommended(false);
    }
    setFeedback(null);
    setPrompt(null);
    setAnswer('');
    setIssueError('');
    setSubmitError('');
    setStale(false);
    setLoading(true);
    setAdvance((value) => value + 1);
  }

  async function submit() {
    setSaving(true);
    setSubmitError('');
    const current = generation.current;
    try {
      const result = await send(path + '/' + prompt.id + '/submit', 'POST', { answer });
      if (current === generation.current) setFeedback(result);
    } catch (failure) {
      if (current !== generation.current) return;
      setSubmitError(failure.message);
      setStale(failure.status === 409 || failure.status === 403 || failure.status === 404);
    } finally {
      if (current === generation.current) setSaving(false);
    }
  }

  const emptyMessage = recommended ? '这道推荐题暂时不能练习' : questionIds?.length === 0 ? '题单已完成'
    : prompt?.cold_start ? '当前暂无可练习的中档题' : '当前暂无可练习的题';

  return <main style={examLayout}>
    <h1>练习</h1>
    <Space orientation="vertical" style={{ width: '100%' }}>
      {prompt && <Space aria-label={'目标难度 ' + prompt.target_level}>
        <span>目标难度</span>
        {[1, 2, 3].map((level) => <Tag key={level} color={level === prompt.target_level ? 'blue' : undefined}>{level}</Tag>)}
      </Space>}
      {loading && <Spin />}
      {issueError && <Alert type="error" title={issueError} action={<Button onClick={() => next()}>重试</Button>} />}
      {prompt?.cold_start && prompt.question && <Alert type="info" title="还没有弱项记录，先做几道中档题" />}
      {prompt && !prompt.question && <Empty description={emptyMessage}>
        {prompt.unavailable_reason && <p>{prompt.unavailable_reason}</p>}
        {questionIds ? <Button onClick={() => next({ reset: true })}>开始默认练习</Button>
          : <Link to="/student/exams">看考试</Link>}
      </Empty>}
      {prompt?.question && <Card title={prompt.question.stem}>
        {feedback ? <>
          <AnswerFeedback feedback={feedback} />
          <Button type="primary" onClick={() => next({ skip: true })}>下一题</Button>
        </> : <Space orientation="vertical">
          <Button type="link" onClick={() => onAskTutor({
            scene: 'practice', question: '能给我一个提示吗？\n\n' + prompt.question.stem,
          })}>问助教</Button>
          <AnswerField question={prompt.question} value={answer} onChange={setAnswer} index={0} />
          {submitError && <Alert type="error" title={submitError} role="alert" />}
          {stale ? <Button type="primary" onClick={() => next()}>重新领题</Button>
            : <Button type="primary" loading={saving} onClick={submit}>提交答案</Button>}
        </Space>}
      </Card>}
    </Space>
  </main>;
}
