import React, { useEffect, useState } from 'react';
import { Alert, Button, Empty, Input, Pagination, Select } from 'antd';
import { Link } from 'react-router';
import { pageOptions, Resource, send, useResource } from './exam-ui.jsx';
import WorkspaceIcon from './WorkspaceIcon.jsx';

const exams = '/api/teacher/exams';
const types = { single: '单选题', multiple: '多选题', fill: '填空题' };
const difficultyNames = { 1: '基础', 2: '中等', 3: '较难' };

export default function WorkspaceSelection({ paperId, onOpen }) {
  const [keyword, setKeyword] = useState('');
  const [difficulty, setDifficulty] = useState();
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const query = new URLSearchParams({ keyword, page, ...(paperId ? { paper_id: paperId } : {}),
    ...(difficulty ? { difficulty } : {}) });
  const questions = useResource('/api/teacher/exam-candidates?' + query);
  const total = questions.data?.total;
  useEffect(() => {
    if (total != null) setPage((current) => Math.min(current, Math.max(1, Math.ceil(total / 20))));
  }, [total]);
  const paper = useResource(paperId ? exams + '/' + paperId : null);

  async function add(id) {
    setBusy(true);
    setError('');
    try {
      await send(exams + '/' + paperId + '/questions/' + id, 'PUT');
      paper.reload();
      questions.reload();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  const current = paper.data;
  const chosen = new Set(current?.questions.map(({ id }) => id));
  return <div className="workspace-select-layout">
  <main className="workspace-page workspace-select-page">
    <h1>选题组卷</h1>
    <p className="workspace-muted">从本人已通过的题目中选择，加入当前试卷。</p>
    {paperId ? <Resource resource={paper}>{(row) => <div className="workspace-paper-summary">
      <div><strong>{row.name}</strong><p className="workspace-muted">已选 {row.questions.length} 题 · {row.status === 'draft' ? '草稿' : '已发布'}</p></div>
      <Button onClick={() => onOpen(row.id)}>看试卷 <WorkspaceIcon name="right" /></Button>
    </div>}</Resource> : <div className="workspace-paper-summary">
      <p>尚未选择试卷。可以新建试卷，或打开已有草稿。</p>
      <Link to="/teacher/exams">新建或打开试卷</Link>
    </div>}
    {error && <Alert type="error" title={error} />}
    <div className="workspace-filters">
      <Input aria-label="搜索已通过题目" placeholder="搜索题干或知识点" value={keyword} allowClear
        onChange={(event) => { setKeyword(event.target.value); setPage(1); }} />
      <Select aria-label="选题难度" allowClear placeholder="全部难度" value={difficulty}
        onChange={(value) => { setDifficulty(value); setPage(1); }}
        options={[1, 2, 3].map((value) => ({ label: difficultyNames[value], value }))} />
      <Link to="/teacher/questions" className="workspace-outline-link">题库管理</Link>
    </div>
    <div className="workspace-list-heading"><h3>可选题目</h3><span className="workspace-muted">仅本人已通过</span></div>
    <Resource resource={questions}>{({ items, total }) => items.length ? <>
      <ul className="workspace-question-list">{items.map((row) => <li key={row.id}>
        <div><strong>{row.stem}</strong><div className="workspace-muted">{[
          types[row.type], row.knowledge_points?.join('、') || '未归类', difficultyNames[row.difficulty],
        ].join(' · ')}</div></div>
        {chosen.has(row.id) ? <span className="workspace-muted workspace-in-paper">已入卷</span> :
          <Button icon={<WorkspaceIcon name="plus" />} disabled={busy || current?.status !== 'draft'}
            aria-label={current?.status === 'published' ? '已锁定' : '加进卷子'}
            onClick={() => add(row.id)}>{current?.status === 'published' ? '已锁定' : '加入'}</Button>}
      </li>)}</ul>
      {total > 20 && <Pagination {...pageOptions(page, total, setPage)} />}
    </> : <Empty description="暂无符合条件的已通过题" />}</Resource>
  </main>
  {current && <footer className="workspace-selection-footer">
    <span className="workspace-muted">{current.status === 'draft' ? '选题会加入当前草稿' : '当前试卷已发布'}</span>
    <Button type="primary" onClick={() => onOpen(current.id)}>查看试卷（{current.questions.length}）</Button>
  </footer>}
  </div>;
}
