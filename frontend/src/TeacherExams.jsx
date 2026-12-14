import React, { useEffect, useState } from 'react';
import { Link } from 'react-router';
import { Alert, Button, Form, Input, Modal, Pagination, Select } from 'antd';
import { optionLetter, pageOptions, QuestionPreview, Resource, send, useResource } from './exam-ui.jsx';
import WorkspaceIcon from './WorkspaceIcon.jsx';
import { WorkspaceDialog, WorkspaceMetrics, WorkspaceView } from './WorkspaceView.jsx';

const path = '/api/teacher/exams';
export const questionTypes = { single: '单选题', multiple: '多选题', fill: '单空填空题' };
export const difficultyNames = { 1: '基础', 2: '中等', 3: '较难' };

export function WorkspaceQuestionRows({ questions, onFocus, actions, initiallyExpanded = null }) {
  const [open, setOpen] = useState(initiallyExpanded);
  return <div className="workspace-paper-questions">{questions.map((row, index) => {
    const id = row.id ?? index;
    const expanded = id === open;
    return <article key={id}>
      <button type="button" className="workspace-paper-question" aria-expanded={expanded}
        onClick={() => { setOpen(expanded ? null : id); onFocus?.(expanded ? null : row, index); }}>
        <span className="workspace-paper-number">{index + 1}</span>
        <span><strong>{row.stem}</strong><small>{[
          questionTypes[row.type], row.knowledge_points?.join('、'), difficultyNames[row.difficulty],
        ].filter(Boolean).join(' · ')}</small></span>
        <WorkspaceIcon name={expanded ? 'down' : 'right'} />
      </button>
      {expanded && <div className="workspace-paper-details">
        {row.options.length > 0 && <ul>{row.options.map((value, i) =>
          <li key={i}>{optionLetter(i)}. {value}</li>)}</ul>}
        <p><strong>标准答案：{row.answer}</strong></p>
        <p>解析：{row.explanation || '暂无解析'}</p>
        {actions?.(row, index, () => { setOpen(null); onFocus?.(null); })}
      </div>}
    </article>;
  })}</div>;
}

function PaperReview({ paperId, onSelectQuestion, onBrowse, onStatus }) {
  const review = useResource(path + '/' + paperId + '/review');
  const [preview, setPreview] = useState(false);
  const [publication, setPublication] = useState(false);
  const [classId, setClassId] = useState();
  const [confirmation, setConfirmation] = useState(null);
  const [removal, setRemoval] = useState(null);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const paper = review.data;
  const draft = paper?.status === 'draft';
  useEffect(() => { if (paper?.status) onStatus(paper.status); }, [paper?.status, onStatus]);
  const classes = useResource(publication ? '/api/classes' : null);
  const previewPaper = useResource(preview ? path + '/' + paperId : null);

  async function act(action) {
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  function openPublication() {
    setError('');
    setConfirmation(null);
    setClassId(undefined);
    setPublication(true);
  }

  const footer = paper && <>
    <span className="workspace-footer-copy">{draft ? '当前草稿已保存' : '试卷已发布'}</span>
    <Button onClick={() => setPreview(true)}>学生视角预览</Button>
    {!draft && <Link className="workspace-outline-link" to={'/teacher/class?paperId=' + paper.id}>看结果</Link>}
    <Button type="primary" disabled={!paper.questions.length} onClick={openPublication}>
      {draft ? '发布试卷' : '再次发布'}
    </Button>
  </>;
  const topics = [...new Set(paper?.questions.flatMap((row) => row.knowledge_points ?? []))];
  return <WorkspaceView title={paper?.name ?? '教师试卷审阅'}
    description={paper && ['试卷编号 ' + paper.id, '高中化学', ...topics].join(' · ')} footer={footer}>
    <Resource resource={review}>{(row) => {
      const basic = row.questions.filter((question) => question.difficulty === 1).length;
      return <>
        <WorkspaceMetrics label="试卷概况" items={[
          ['题目总数', row.questions.length], ['题型数', new Set(row.questions.map((question) => question.type)).size],
          ['基础 / 其他', basic + ' / ' + (row.questions.length - basic)],
        ]} />
        {!publication && !removal && error && <Alert type="error" title={error} role="alert" />}
        {notice && <Alert type="success" title={notice} />}
        <div className="workspace-list-heading workspace-review-heading">
          <h2>题目清单</h2>
          {draft && <Button icon={<WorkspaceIcon name="plus" />} onClick={onBrowse}>从题库加题</Button>}
        </div>
        {row.questions.length ? <WorkspaceQuestionRows questions={row.questions}
          onFocus={(question, index) => onSelectQuestion?.(question?.id, index)}
          actions={draft ? (question, index, collapse) => <Button
            icon={<WorkspaceIcon name="trash" />} disabled={busy} aria-label={'移除第' + (index + 1) + '题'}
            onClick={() => { setError(''); setRemoval({ question, collapse }); }} /> : undefined}
        /> : <p className="workspace-module-empty">这份试卷还没有题目。可以从题库添加，或请助教推荐。</p>}
      </>;
    }}</Resource>
    {removal && <WorkspaceDialog open title="确认移除试卷题目？" okText="确认移除" cancelText="取消"
      confirmLoading={busy} keyboard={!busy} okButtonProps={{ danger: true }} cancelButtonProps={{ disabled: busy }}
      onCancel={() => { setRemoval(null); setError(''); }}
      onOk={() => act(async () => {
        await send(path + '/' + paperId + '/questions/' + removal.question.id, 'DELETE');
        removal.collapse();
        setRemoval(null);
        review.reload();
      })}>
      {error && <Alert type="error" title={error} role="alert" />}
      <p>{removal.question.stem}</p>
      <p>该题将从当前试卷移除，题目仍保留在题库。</p>
    </WorkspaceDialog>}
    <Modal title="学生视角预览" open={preview} onCancel={() => setPreview(false)} footer={null}
      centered className="question-bank-dialog workspace-dialog">
      <Resource resource={previewPaper}>{(row) => <ol>{row.questions.map((question) =>
        <li key={question.id}><QuestionPreview question={question} /></li>)}</ol>}</Resource>
    </Modal>
    <WorkspaceDialog title={confirmation ? '确认发布' : '选择发布班级'} open={publication} confirmLoading={busy}
      okText={confirmation ? '确认发布' : '下一步'} cancelText="取消" keyboard={!busy}
      cancelButtonProps={{ disabled: busy }} okButtonProps={{ disabled: !classId }}
      onCancel={() => { setPublication(false); setError(''); }}
      onOk={() => act(async () => {
        const endpoint = path + '/' + paperId + '/classes/' + classId + '/publication';
        if (!confirmation) {
          setConfirmation(await send(endpoint, 'GET'));
          return;
        }
        const { recipient_count } = await send(endpoint, 'POST');
        setNotice('发布完成，本次发给 ' + recipient_count + ' 人');
        setPublication(false);
        review.reload();
      })}>
      {error && <Alert type="error" title={error} role="alert" />}
      {confirmation ? <p>发布给 {confirmation.class_name}，预计收到卷的学生 {confirmation.recipient_count} 人。</p>
        : <Resource resource={classes}>{(rows) => <div className="workspace-dialog-field">
          <label htmlFor="workspace-publish-class">发布班级</label>
          <Select id="workspace-publish-class" aria-label="发布班级" placeholder={rows.length ? '请选择班级' : '暂无可发布班级'}
            value={classId} disabled={busy} onChange={setClassId}
            options={rows.map(({ id, name }) => ({ value: id, label: name }))} />
        </div>}</Resource>}
    </WorkspaceDialog>
  </WorkspaceView>;
}

function PaperList({ currentPaperId, onPaper }) {
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const papers = useResource(path + '?page=' + page);
  const [form] = Form.useForm();

  async function create({ name }) {
    setBusy(true);
    setError('');
    try {
      const created = await send(path, 'POST', { name });
      setCreating(false);
      onPaper(created.id);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  const footer = <>
    {currentPaperId && <Button onClick={() => onPaper(currentPaperId)}>当前试卷</Button>}
    <Button type="primary" onClick={() => { setError(''); form.resetFields(); setCreating(true); }}>新建试卷</Button>
  </>;
  return <WorkspaceView title="组卷" description="查看试卷列表，新建、预览或发布试卷。" footer={footer}>
    <Resource resource={papers}>{({ items, total }) => items.length ? <>
      <div className="workspace-module-rows">{items.map((row) => <article key={row.id}>
        <div><strong>{row.name}</strong><small>试卷编号 {row.id} · {row.question_count} 题 · {row.status === 'draft' ? '草稿' : '已发布'}</small></div>
        <Button onClick={() => onPaper(row.id)}>打开试卷</Button>
      </article>)}</div>
      {total > 20 && <Pagination className="workspace-module-pagination" {...pageOptions(page, total, setPage)} />}
    </> : <p className="workspace-module-empty">暂无已保存的试卷。</p>}</Resource>
    <WorkspaceDialog title="新建试卷" open={creating} footer={null} forceRender keyboard={!busy}
      onCancel={() => { setCreating(false); setError(''); }}
      afterOpenChange={(visible) => { if (visible) form.getFieldInstance('name')?.focus(); }}>
      <Form form={form} layout="vertical" requiredMark={false} disabled={busy} onFinish={create}>
        {error && <Alert type="error" title={error} role="alert" />}
        <Form.Item name="name" label="试卷名称" rules={[{ required: true, whitespace: true, message: '请填写试卷名称' }]}><Input /></Form.Item>
        <div className="question-bank-dialog-actions">
          <Button onClick={() => setCreating(false)}>取消</Button>
          <Button type="primary" htmlType="submit" loading={busy}>创建试卷</Button>
        </div>
      </Form>
    </WorkspaceDialog>
  </WorkspaceView>;
}

export default function TeacherExams({ paperId, currentPaperId, onPaper, onSelectQuestion, onBrowse, onStatus }) {
  return paperId ? <PaperReview key={paperId} paperId={paperId} onSelectQuestion={onSelectQuestion} onBrowse={onBrowse}
    onStatus={onStatus} /> : <PaperList currentPaperId={currentPaperId} onPaper={onPaper} />;
}
