import React, { useEffect, useId, useRef, useState } from 'react';
import { Alert, Button, Card, Empty, Form, Input, Select, Spin, Typography } from 'antd';
import { Link, useLocation } from 'react-router';
import ChatAnswer from './ChatAnswer.jsx';
import { request } from './api.js';
import WorkspaceIcon from './WorkspaceIcon.jsx';

const teacherShortcuts = [
  ['起草一道题', '出一道氧化还原反应单选题'],
  ['组一张卷', '从我题库里已通过的题中选 5 道，组一张新卷。知识点、难度和题型不限。'],
  ['搜题', '找 5 道中等的离子反应题。'],
  ['查知识点', '知识点：氧化还原反应'],
  ['看班级学情', '查一下当前班级的学情，哪些知识点错得多？'],
];

const studentShortcuts = [
  ['问概念', '用一个例子讲讲什么是强电解质。'],
  ['搜题', '找 3 道基础的物质的量题。'],
  ['查知识点', '知识点：氧化还原反应'],
  ['看我的学情', '我最近考得怎么样？哪些知识点最薄弱？'],
  ['讲错题', '第【填写题号】题我为什么错？'],
  ['推荐练习', '推荐几道练习题。'],
  ['到期复习', '今天有哪些到期复习题？'],
  ['加入复习', '请把第【填写题号】题加入复习'],
];

export default function ChatPage({ taskId, focus, onProposal, onComplete, taskTitle, visible = true,
  artifacts = [], onOpenArtifact, workspace = Boolean(taskId), tutorRequest, onFocusChat, onPractice } = {}) {
  const { state } = useLocation();
  const [message, setMessage] = useState(workspace ? '' : state?.question ?? '');
  const [helpDraft, setHelpDraft] = useState(null);
  const [turns, setTurns] = useState([]);
  const [classes, setClasses] = useState([]);
  const [classId, setClassId] = useState(null);
  const [pending, setPending] = useState('');
  const [tools, setTools] = useState([]);
  const [questionIds, setQuestionIds] = useState([]);
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [retryTurn, setRetryTurn] = useState(null);
  const [historyFailed, setHistoryFailed] = useState(false);
  const [historyVersion, setHistoryVersion] = useState(0);
  const active = useRef(null);
  const transcript = useRef(null);
  const composer = useRef(null);
  const focusRequested = useRef(false);
  const hiddenInputId = useId();
  const inputId = visible ? 'chat-message' : hiddenInputId;

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    setHistoryFailed(false);
    const url = '/api/chat/history' + (taskId ? '?' + new URLSearchParams({ task_id: taskId }) : '');
    request(url, { signal: controller.signal }).then((history) => {
      if (controller.signal.aborted) return;
      setTurns(history.turns);
      setClasses(history.classes);
      setClassId(history.class_id);
      setPending(history.pending ?? '');
    }).catch((failure) => {
      if (!controller.signal.aborted) {
        setHistoryFailed(true);
        setError(failure.message);
      }
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => {
      controller.abort();
      active.current?.abort();
    };
  }, [historyVersion, taskId]);

  useEffect(() => {
    if (!tutorRequest) return;
    focusRequested.current = true;
    if (typeof tutorRequest.question === 'string') {
      setHelpDraft({ message: tutorRequest.question, scene: tutorRequest.scene ?? 'chat' });
    }
  }, [tutorRequest]);

  useEffect(() => {
    if (!focusRequested.current || loading || sending) return;
    focusRequested.current = false;
    composer.current?.focus();
  }, [tutorRequest, loading, sending]);

  useEffect(() => {
    if (workspace && transcript.current) transcript.current.scrollTop = transcript.current.scrollHeight;
  }, [workspace, turns, tools, sending, artifacts.length]);

  const draft = helpDraft?.message ?? message;
  const shortcuts = taskId ? [...teacherShortcuts] : studentShortcuts;
  if (taskId) {
    const paperNumber = focus?.paperStatus === 'published' ? focus.target.paper_id : '【填写编号】';
    shortcuts.push(['查考试结果', '请查当前班试卷编号为 ' + paperNumber + ' 的考试结果。']);
  }
  if (taskId && focus?.target?.proposal_id) {
    shortcuts.push(['改题目草稿', '把当前选中的题目草稿改简单一点，保留知识点。']);
  }
  if (taskId && focus?.target?.paper_id && focus.paperStatus !== 'published') {
    shortcuts.push(['补题', '给当前试卷再加一道关于电子转移的题。']);
    if (focus.target.selected_question_id) {
      shortcuts.push(['换题', '把当前选中的题换成一道基础题。']);
    }
  }

  async function submit(selectedClass, retry) {
    const question = retry?.question ?? (selectedClass === undefined ? draft.trim() : pending);
    const messageScene = retry?.scene ?? helpDraft?.scene ?? 'chat';
    if ((!question && selectedClass === undefined) || active.current) return;
    const controller = new AbortController();
    active.current = controller;
    if (selectedClass === undefined && !retry) {
      if (helpDraft) setHelpDraft(null);
      else setMessage('');
    }

    setSending(true);
    setError('');
    setRetryTurn(null);
    setTools([]);
    setQuestionIds([]);
    setPending('');
    if (question) setTurns((previous) => [...previous, { question, answer: '' }]);

    try {
      const body = selectedClass === undefined
        ? { message: question, scene: messageScene }
        : { class_id: selectedClass };
      if (taskId) Object.assign(body, focus?.target, { task_id: taskId });
      const response = await request('/api/chat', {
        method: 'POST',
        body: JSON.stringify(body),
        signal: controller.signal,
      }, { stream: true });
      let failed = false;
      let needsClass = false;
      for await (const { event, data } of readEvents(response)) {
        if (event === 'done') {
          if (!failed && !needsClass && selectedClass !== undefined) setClassId(selectedClass);
          onComplete?.(taskId);
          return;
        }
        if (event === 'proposal') onProposal?.(taskId, data);
        if (event === 'tool') {
          if (data.classes) {
            needsClass = true;
            setClasses(data.classes);
            setClassId(null);
            setPending(question);
            if (question) setTurns((previous) => previous.slice(0, -1));
          }
          if (data.question_ids) setQuestionIds(data.question_ids);
          setTools((previous) => [...previous, data.message]);
        }
        if (event !== 'text') continue;
        if (data.error) {
          failed = true;
          setRetryTurn({ selectedClass, question, scene: messageScene });
          setError(data.text);
          continue;
        }
        setTurns((previous) => previous.map((turn, index) => index === previous.length - 1
          ? { ...turn, answer: turn.answer + data.text,
              practice_recommendation: data.practice_recommendation ?? turn.practice_recommendation }
          : turn));
      }
      throw new Error('连接已中断，请重试');
    } catch (failure) {
      if (!controller.signal.aborted) {
        setRetryTurn({ selectedClass, question, scene: messageScene });
        setError(failure.message);
      }
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setSending(false);
    }
  }

  return (
    <main className={workspace ? 'teacher-chat' : undefined} style={workspace ? undefined :
      { maxWidth: 840, margin: '32px auto', padding: '0 16px' }}>
      <header className={workspace ? 'teacher-chat-header' : undefined}>
        {taskId ? <strong><WorkspaceIcon name="chat" /> AI 助教</strong> : workspace
          ? <Link to="/student/chat" onClick={(event) => {
            if (event.button === 0 && !event.metaKey && !event.ctrlKey && !event.altKey && !event.shiftKey) {
              event.preventDefault();
              onFocusChat?.();
            }
          }}><WorkspaceIcon name="chat" /> AI 助教</Link>
          : <Typography.Title level={1}>AI 助教</Typography.Title>}
        {classes.length > 0 && <Select aria-label="选择班级" placeholder="选择班级" value={classId}
          options={classes.map(({ id, name }) => ({ value: id, label: name }))}
          disabled={sending} onChange={(value) => submit(value)} style={{ minWidth: taskId ? 115 : 180 }} />}
      </header>
      <div className={workspace ? 'teacher-transcript' : undefined} ref={transcript}>
        <div className={workspace ? 'teacher-chat-flow' : undefined} style={workspace ? undefined :
          { display: 'flex', flexDirection: 'column', gap: 16 }}>
        {taskId && <div className="teacher-chat-title">
          <h2>{taskTitle || '新任务'}</h2>
          <p className="workspace-muted">从已通过的题库中选题，边聊边调整试卷。</p>
        </div>}
        {pending && <Alert type="info" title="选择班级后继续提问" description={pending} />}
        {loading && <Spin />}
        {!loading && !turns.length && !pending && (taskId
          ? <p className="workspace-muted">输入一个化学问题开始对话。</p>
          : <Empty description="还没有对话，输入一个化学问题开始" />)}
        {turns.map(({ question, answer, practice_recommendation }, index) => taskId ? (
          <article className="teacher-turn" key={index}>
            <p className="teacher-bubble">{question}</p>
            {(answer || (index === turns.length - 1 && tools.length > 0)) && <div className="teacher-reply">
              <strong><span className="teacher-assist-mark"><WorkspaceIcon name="star" /></span>化学助教</strong>
              {index === turns.length - 1 && tools.length > 0 && <div className="teacher-tool" aria-live="polite">
                {tools.map((tool, toolIndex) => <div key={toolIndex}>{tool}</div>)}
              </div>}
              {answer && <ChatAnswer answer={answer} />}
            </div>}
          </article>
        ) : (
          <Card key={index}>
            <Typography.Paragraph strong>{question}</Typography.Paragraph>
            {index === turns.length - 1 && tools.length > 0 && <div aria-live="polite">
              {tools.map((tool, toolIndex) => <div key={toolIndex}>{tool}</div>)}
            </div>}
            {answer && <ChatAnswer answer={answer} />}
            {practice_recommendation && <Link to="/student/practice" onClick={onPractice}
              state={{ questionIds: practice_recommendation.question_ids ?? [practice_recommendation.question_id],
                recommended: !practice_recommendation.question_ids }}>去练</Link>}
          </Card>
        ))}
        {artifacts.map((item) => <button key={item.id} type="button" className="teacher-artifact"
          onClick={() => onOpenArtifact?.(item.id)}>
          <WorkspaceIcon name="paper" />
          <span><strong>{item.payload.name || '题目草稿'}</strong>
            <small>{item.payload.questions.length} 道题 · {item.saved ? '已保存' : '待确认'}</small></span>
          <WorkspaceIcon name="right" />
        </button>)}
        {questionIds.length > 0 && <Link to="/student/practice" onClick={onPractice} state={{ questionIds }}>去练</Link>}
        {sending && <span role="status"><Spin size="small" /> 助教正在回答</span>}
        {error && <Alert type="error" title={error} showIcon action={historyFailed || retryTurn
          ? <Button aria-label="重试" onClick={() => historyFailed
            ? setHistoryVersion((version) => version + 1)
            : submit(retryTurn.selectedClass, retryTurn)}>重试</Button>
          : undefined} />}
        </div>
      </div>
        <Form className={workspace ? 'teacher-composer' : undefined} layout="vertical" onFinish={() => submit()}>
          {workspace && <div className="teacher-shortcuts" role="group" aria-label="快捷提示">
            {shortcuts.map(([label, prompt]) => <Button key={label} htmlType="button" disabled={sending || loading}
              onClick={() => {
                setHelpDraft(null);
                setMessage(prompt);
                composer.current?.focus({ cursor: 'end' });
              }}>{label}</Button>)}
          </div>}
          {taskId ? <>
            <div className="teacher-entry">
              <Input.TextArea ref={composer} id={inputId} aria-label="问题" placeholder="问助教，或说说你想怎么改…"
                rows={2} value={message} maxLength={4000} disabled={sending || loading}
                onChange={(event) => setMessage(event.target.value)} />
              <Button className="teacher-send" htmlType="submit" aria-label="发送" title="发送"
                icon={<WorkspaceIcon name="arrow" />} disabled={sending || loading || !message.trim()} />
            </div>
            <p className="workspace-muted teacher-composer-hint">{focus?.label || '可输入组卷要求，或在右栏选择一道题。'}</p>
          </> : workspace ? <>
            {helpDraft && <Button type="text" size="small" onClick={() => {
              setHelpDraft(null);
              composer.current?.focus();
            }}>取消求助</Button>}
            <div className="teacher-entry">
              <Input.TextArea ref={composer} id={inputId} aria-label="问题" placeholder="输入你想问的化学问题…"
                rows={2} value={draft} maxLength={4000} disabled={sending || loading}
                onChange={(event) => {
                  const value = event.target.value;
                  if (helpDraft) setHelpDraft({ ...helpDraft, message: value });
                  else setMessage(value);
                }} />
              <Button className="teacher-send" htmlType="submit" aria-label="发送" title="发送"
                icon={<WorkspaceIcon name="arrow" />} disabled={sending || loading || !draft.trim()} />
            </div>
          </> : <>
          <Form.Item label="问题" htmlFor={inputId}>
            <Input.TextArea id={inputId} rows={3} value={message} maxLength={4000}
              disabled={sending || loading} onChange={(event) => setMessage(event.target.value)} />
          </Form.Item>
          <Button type="primary" htmlType="submit" disabled={sending || loading || !message.trim()}>
            发送
          </Button>
          </>}
        </Form>
    </main>
  );
}

async function* readEvents(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = '';
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) return;
      pending += value;
      let boundary;
      while ((boundary = /\r?\n\r?\n/.exec(pending))) {
        const lines = pending.slice(0, boundary.index).split(/\r?\n/);
        pending = pending.slice(boundary.index + boundary[0].length);
        const event = lines.find((line) => line.startsWith('event: '))?.slice(7);
        const data = lines.filter((line) => line.startsWith('data: ')).map((line) => line.slice(6)).join('\n');
        if (event && data) yield { event, data: JSON.parse(data) };
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
