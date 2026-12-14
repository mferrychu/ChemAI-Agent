import React, { useState } from 'react';
import { Alert, Button, Checkbox, Form, Input, Select } from 'antd';
import { Resource, send, useResource } from './exam-ui.jsx';
import { difficultyNames, questionTypes, WorkspaceQuestionRows } from './TeacherExams.jsx';
import { WorkspaceDialog, WorkspaceMetrics, WorkspaceView } from './WorkspaceView.jsx';
import WorkspaceIcon from './WorkspaceIcon.jsx';

function QuestionEditor({ question, busy, error, savingDraft, onClose, onUpdate }) {
  const [form] = Form.useForm();
  const type = Form.useWatch('type', form) ?? question.type;
  return <WorkspaceDialog title={savingDraft ? '新建题目' : '编辑题目'} open keyboard={!busy} footer={null} onCancel={onClose}
    afterOpenChange={(visible) => { if (visible) form.getFieldInstance('stem')?.focus(); }}>
    <Form form={form} layout="vertical" disabled={busy} requiredMark={false}
      initialValues={{ ...question, options: question.options.join('\n') }}
      onFinish={(values) => onUpdate({
        ...values, options: values.type === 'fill' ? [] : (values.options ?? '').split(/\r?\n/).filter((item) => item.trim()),
      })}>
      {error && <Alert type="error" title={error} role="alert" />}
      <Form.Item label="题干" name="stem" rules={[{ required: true, whitespace: true }]}><Input.TextArea /></Form.Item>
      <Form.Item label="题型" name="type">
        <Select options={Object.entries(questionTypes).map(([value, label]) => ({ value, label }))} />
      </Form.Item>
      <Form.Item label="选项" name="options"><Input.TextArea disabled={type === 'fill'} /></Form.Item>
      <Form.Item label="标准答案" name="answer" rules={[{ required: true, whitespace: true }]}><Input /></Form.Item>
      <Form.Item label="解析" name="explanation"><Input.TextArea /></Form.Item>
      <Form.Item label="难度" name="difficulty">
        <Select options={Object.entries(difficultyNames).map(([value, label]) => ({ value: Number(value), label }))} />
      </Form.Item>
      <div className="question-bank-dialog-actions">
        <Button onClick={onClose}>取消</Button>
        <Button type="primary" htmlType="submit" loading={busy}>{savingDraft ? '保存草稿' : '更新任务草稿'}</Button>
      </div>
    </Form>
  </WorkspaceDialog>;
}

export default function WorkspaceProposal({ proposal, taskId, onChange, onFocus, onSave }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [editing, setEditing] = useState(null);
  const [confirming, setConfirming] = useState(false);
  const [adding, setAdding] = useState(false);
  const { payload, version, saved, stale } = proposal;
  const paper = payload.kind === 'paper';
  const editable = !saved && !stale;
  const [selected, setSelected] = useState(() => payload.questions.map((_, index) => index));
  const [name, setName] = useState(payload.name);
  const [candidate, setCandidate] = useState(null);
  const candidates = useResource(adding ? '/api/questions?status=approved' : null);
  const path = '/api/teacher/tasks/' + taskId + '/proposals/' + proposal.id;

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

  async function update(fields) {
    const result = await send(path, 'PATCH', { version, ...fields });
    onChange(result);
    return result;
  }

  const ids = paper ? payload.questions.map(({ id }) => id) : [];
  const basic = payload.questions.filter((row) => row.difficulty === 1).length;
  const save = (revision = version) => send(path + '/save', 'POST', paper ? { version: revision } :
    { version: revision, selected });
  const footer = editable && <>
    <span className="workspace-footer-copy">确认后写入{paper ? '试卷' : '题库'}</span>
    <Button type="primary" loading={busy} disabled={paper ? name !== payload.name : !selected.length}
      onClick={() => {
        if (paper) act(async () => onSave(await save()));
        else {
          setError('');
          setConfirming(true);
          if (selected.length === 1) setEditing(selected[0]);
        }
      }}>{paper ? '保存试卷草稿' : '保存到题库'}</Button>
  </>;

  return <WorkspaceView title={paper ? '试卷建议' : '题目草稿'}
    description={paper ? payload.name : saved ? '已确认保存' : '查看助教生成的题目，确认后保存为题库草稿。'}
    footer={footer}>
    {paper && <WorkspaceMetrics label="试卷概况" items={[
      ['题目总数', ids.length], ['题型数', new Set(payload.questions.map(({ type }) => type)).size],
      ['基础 / 其他', basic + ' / ' + (ids.length - basic)],
    ]} />}
    {editing === null && !adding && !confirming && error && <Alert type="error" title={error} role="alert" />}
    {stale && <Alert type="warning" title="原内容已有更新，请重新生成建议或选择修改目标。" />}
    {paper && editable && !payload.paper_id && <div className="workspace-module-toolbar workspace-proposal-name">
      <Input aria-label="试卷名称" value={name} disabled={busy} onChange={(event) => setName(event.target.value)} />
      {name !== payload.name && <Button disabled={busy} onClick={() => act(() => update({ name, question_ids: ids }))}>更新名称</Button>}
    </div>}
    {paper && <div className="workspace-list-heading workspace-review-heading">
      <h2>题目清单</h2>
      {editable && <Button icon={<WorkspaceIcon name="plus" />} onClick={() => { setError(''); setAdding(true); }}>从题库加题</Button>}
    </div>}
    {!paper && editable && payload.questions.length > 1 && <Checkbox.Group className="workspace-proposal-options"
      value={selected} onChange={setSelected}
      options={payload.questions.map((_, index) => ({ value: index, label: '保存第 ' + (index + 1) + ' 题' }))} />}
    {payload.questions.length ? <WorkspaceQuestionRows questions={payload.questions}
      initiallyExpanded={paper ? null : 0}
      onFocus={(row, index) => { if (!paper) onFocus(row ? index : null); }}
      actions={editable ? (row, index, collapse) => paper
        ? <Button icon={<WorkspaceIcon name="trash" />} disabled={busy} aria-label={'移除第' + (index + 1) + '题'}
          onClick={() => act(async () => {
            await update({ name, question_ids: ids.filter((id) => id !== row.id) });
            collapse();
          })} />
        : <Button disabled={busy} onClick={() => { setError(''); onFocus(index); setEditing(index); }}>编辑题目</Button>
        : undefined} /> : <p className="workspace-module-empty">{paper ? '这份试卷还没有题目。' : '暂无题目草稿。'}</p>}
    {editing !== null && <QuestionEditor question={payload.questions[editing]} busy={busy} error={error} savingDraft={confirming}
      onClose={() => { if (!busy) { setError(''); setEditing(null); setConfirming(false); } }}
      onUpdate={(replacement) => act(async () => {
        const result = await update({ questions: payload.questions.map((item, index) => index === editing ? replacement : item) });
        if (confirming) onSave(await save(result.version));
        setEditing(null);
        setConfirming(false);
      })} />}
    {confirming && editing === null && <WorkspaceDialog title="确认保存题目草稿" open keyboard={!busy}
      okText="保存草稿" cancelText="取消" confirmLoading={busy} cancelButtonProps={{ disabled: busy }}
      onCancel={() => { setError(''); setConfirming(false); }}
      onOk={() => act(async () => { onSave(await save()); setConfirming(false); })}>
      {error && <Alert type="error" title={error} role="alert" />}
      <p>将选中的 {selected.length} 道题保存为题库草稿。</p>
      <ol>{selected.map((index) => <li key={index}>{payload.questions[index].stem}</li>)}</ol>
    </WorkspaceDialog>}
    {paper && <WorkspaceDialog title="从题库加题" open={adding} okText="加入建议草稿" cancelText="取消"
      confirmLoading={busy} keyboard={!busy} okButtonProps={{ disabled: !candidate || !name.trim() }}
      onCancel={() => { if (!busy) { setAdding(false); setError(''); } }}
      onOk={() => act(async () => {
        await update({ name, question_ids: [...ids, candidate] });
        setCandidate(null);
        setAdding(false);
      })}>
      {adding && error && <Alert type="error" title={error} role="alert" />}
      <Resource resource={candidates}>{(rows) => <div className="workspace-dialog-field">
        <label htmlFor="proposal-question">选择一道已通过题</label>
        <Select id="proposal-question" aria-label="建议草稿可加题" value={candidate} onChange={setCandidate}
          showSearch={{ optionFilterProp: 'label' }}
          options={rows.filter(({ id }) => !ids.includes(id)).map(({ id, stem }) => ({ value: id, label: stem }))} />
      </div>}</Resource>
    </WorkspaceDialog>}
  </WorkspaceView>;
}
