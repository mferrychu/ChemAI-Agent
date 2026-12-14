import React, { useEffect, useState } from 'react';
import { Alert, Button, Form, Input, message, Modal, Pagination, Select, Spin } from 'antd';
import QuestionClassification from './QuestionClassification.jsx';
import { optionLetter, pageOptions, send, useResource } from './exam-ui.jsx';
import './question-bank.css';

const types = { single: '单选题', multiple: '多选题', fill: '单空填空题' };
const statuses = { approved: '已通过', draft: '草稿', pending: '待复核' };
const levels = { 1: '基础', 2: '中等', 3: '较难' };
const optionsFor = (labels) => Object.entries(labels).map(([value, label]) => ({ value, label }));
const summary = (row) => [
  types[row.type], levels[row.difficulty], statuses[row.status], row.knowledge_points?.join('、'),
].filter(Boolean).join(' · ');

export default function QuestionBank() {
  const [notifications, notificationHolder] = message.useMessage();
  const [query, setQuery] = useState({ keyword: '', difficulty: '', status: '', page: 1 });
  const [keyword, setKeyword] = useState('');
  const [dialog, setDialog] = useState(null);
  const [actionError, setActionError] = useState('');
  const [busy, setBusy] = useState(false);
  const [form] = Form.useForm();
  const kind = Form.useWatch('type', form);
  const formOpen = dialog?.kind === 'form';
  const row = dialog?.row;

  const params = new URLSearchParams({ page: query.page, include_topics: 'true' });
  for (const key of ['keyword', 'difficulty', 'status']) {
    if (query[key]) params.set(key, query[key]);
  }
  const { data, error: listError, reload } = useResource('/api/questions?' + params);
  const total = data?.total ?? 0;
  useEffect(() => {
    const last = Math.max(1, Math.ceil(total / 20));
    if (data && query.page > last) setQuery((current) => ({ ...current, page: last }));
  }, [data, query.page, total]);

  useEffect(() => {
    const timer = setTimeout(() => {
      const value = keyword.trim();
      setQuery((current) => current.keyword === value ? current : { ...current, keyword: value, page: 1 });
    }, 200);
    return () => clearTimeout(timer);
  }, [keyword]);

  function openForm(question) {
    setActionError('');
    form.resetFields();
    form.setFieldsValue(question
      ? { ...question, difficulty: String(question.difficulty), options: question.options.join('\n') }
      : { type: 'single', difficulty: '1' });
    setDialog({ kind: 'form', row: question });
  }

  function close() {
    setActionError('');
    setDialog(null);
  }

  async function change(question, status) {
    setBusy(true);
    setActionError('');
    try {
      const url = '/api/questions/' + question.id;
      if (status) await send(url + '/status', 'PATCH', { status });
      else await send(url, 'DELETE');
      close();
      reload();
    } catch (error) {
      setActionError(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function confirmDelete(question) {
    setBusy(true);
    setActionError('');
    try {
      const refs = await send('/api/questions/' + question.id + '/references', 'GET');
      if (refs.reference_count) setActionError('这道题曾被 ' + refs.reference_count + ' 份试卷使用，不能删除');
      else if (refs.learning_reference) setActionError(refs.learning_reference);
      else setDialog({ kind: 'delete', row: question });
    } catch (error) {
      setActionError(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function save(values) {
    setBusy(true);
    setActionError('');
    try {
      const options = values.type === 'fill' ? [] : (values.options ?? '').split(/\r?\n/).filter((line) => line.trim());
      await send(row ? '/api/questions/' + row.id : '/api/questions', row ? 'PUT' : 'POST',
        { ...values, options, difficulty: Number(values.difficulty) });
      close();
      reload();
      notifications.success('题目草稿已保存');
    } catch (error) {
      setActionError(error.message);
    } finally {
      setBusy(false);
    }
  }

  const errorNotice = actionError && <Alert type="error" title={actionError} role="alert" />;

  return <section className="question-bank">
    {notificationHolder}
    <main className="question-bank-scroll">
      <div className="question-bank-inner">
        <header className="question-bank-intro">
          <h1>题库管理</h1>
          <p>管理本人题目，审核通过后可用于组卷。</p>
        </header>
        <div className="question-bank-filters">
          <Input aria-label="搜索题库管理" placeholder="搜索题干或知识点" value={keyword}
            onChange={(event) => setKeyword(event.target.value)} />
          <Select aria-label="难度" value={query.difficulty}
            onChange={(difficulty) => setQuery((current) => ({ ...current, difficulty, page: 1 }))}
            options={[{ value: '', label: '全部难度' }, ...optionsFor(levels)]} />
          <Select aria-label="审核状态" value={query.status}
            onChange={(status) => setQuery((current) => ({ ...current, status, page: 1 }))}
            options={[{ value: '', label: '全部审核状态' }, ...optionsFor(statuses)]} />
        </div>
        {!dialog && errorNotice}
        {listError ? <Alert type="error" title={listError} action={<Button onClick={reload}>重试</Button>} />
          : !data ? <div className="question-bank-loading" role="status"><Spin /> 正在加载</div>
          : <div className="question-bank-list" aria-label="题库题目">
            {data.items.length === 0 && <p className="question-bank-empty">没有匹配的题目。</p>}
            {data.items.map((question) => <article key={question.id} className="question-bank-row">
              <div>
                <strong>{question.stem}</strong>
                <p>{summary(question)}</p>
              </div>
              <div className="question-bank-actions">
                <Button onClick={() => setDialog({ kind: 'details', row: question })}>查看</Button>
                {question.status !== 'approved' && <Button disabled={busy} onClick={() => openForm(question)}>编辑</Button>}
                <Button disabled={busy} onClick={() => setDialog({ kind: 'classification', row: question })}>调整知识点</Button>
                {question.status === 'draft' && <Button disabled={busy} onClick={() => change(question, 'pending')}>标待复核</Button>}
                {question.status !== 'approved' && <Button disabled={busy}
                  onClick={() => setDialog({ kind: 'approve', row: question })}>通过</Button>}
                <Button disabled={busy} onClick={() => confirmDelete(question)}>删除</Button>
              </div>
            </article>)}
          </div>}
        {total > 20 && <Pagination className="question-bank-pagination"
          {...pageOptions(query.page, total, (page) => setQuery((current) => ({ ...current, page })))} />}
      </div>
    </main>
    <footer className="question-bank-footer">
      <Button type="primary" onClick={() => openForm()}>新建题目</Button>
    </footer>
    <Modal centered forceRender width={500} closable={false} mask={{ closable: false }}
      className="question-bank-dialog" title={row && formOpen ? '编辑题目' : '新建题目'}
      open={formOpen} footer={null} keyboard={!busy} onCancel={close}
      afterOpenChange={(visible) => { if (visible) form.getFieldInstance('stem')?.focus(); }}>
      <Form form={form} layout="vertical" requiredMark={false} onFinish={save}>
        {formOpen && errorNotice}
        <Form.Item name="stem" label="题干" rules={[{ required: true, whitespace: true, message: '请填写题干' }]}><Input.TextArea /></Form.Item>
        <Form.Item name="type" label="题型"><Select options={optionsFor(types)} /></Form.Item>
        <Form.Item name="options" label="选项"><Input.TextArea disabled={kind === 'fill'} /></Form.Item>
        <Form.Item name="answer" label="标准答案" rules={[{ required: true, whitespace: true, message: '请填写标准答案' }]}><Input /></Form.Item>
        <Form.Item name="explanation" label="解析"><Input.TextArea /></Form.Item>
        <Form.Item name="difficulty" label="难度"><Select options={optionsFor(levels)} /></Form.Item>
        <div className="question-bank-dialog-actions">
          <Button disabled={busy} onClick={close}>取消</Button>
          <Button type="primary" htmlType="submit" loading={busy}>保存草稿</Button>
        </div>
      </Form>
    </Modal>
    {dialog?.kind === 'details' && <Modal open centered width={500} closable={false} mask={{ closable: false }}
      className="question-bank-dialog" title="题目详情" onCancel={close}
      footer={<Button onClick={close}>关闭</Button>}>
      <p className="question-bank-preserve">{row.stem}</p>
      <p>{summary(row)}</p>
      {row.options.length > 0 && <p className="question-bank-preserve">
        {row.options.map((option, index) => optionLetter(index) + '. ' + option).join('\n')}
      </p>}
      <p>标准答案：{row.answer}</p>
      <p>解析：{row.explanation || '暂无'}</p>
    </Modal>}
    {(dialog?.kind === 'approve' || dialog?.kind === 'delete') && <Modal open centered width={500}
      closable={false} mask={{ closable: false }} keyboard={!busy} className="question-bank-dialog"
      title={dialog.kind === 'approve' ? '审核通过' : '确认删除这道题？'}
      okText={dialog.kind === 'approve' ? '确认通过' : '删除题目'} cancelText="取消"
      confirmLoading={busy} cancelButtonProps={{ disabled: busy }} okButtonProps={{ danger: dialog.kind === 'delete' }}
      onCancel={close} onOk={() => change(row, dialog.kind === 'approve' ? 'approved' : undefined)}>
      {errorNotice}
      <p>{dialog.kind === 'approve' ? '通过后题干、选项、答案和解析将锁定，可继续调整知识点。' : row.stem}</p>
    </Modal>}
    {dialog?.kind === 'classification' && <QuestionClassification question={row} onClose={close}
      onSaved={() => { close(); reload(); }} />}
  </section>;
}
