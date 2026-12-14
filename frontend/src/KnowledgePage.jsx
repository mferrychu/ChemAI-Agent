import React, { useState } from 'react';
import { Alert, Button, Form, Input, Select } from 'antd';
import { Resource, send, useResource } from './exam-ui.jsx';
import { WorkspaceDialog, WorkspacePanel, WorkspaceView } from './WorkspaceView.jsx';

const path = '/api/teacher/knowledge';

export default function KnowledgePage({ teacherId }) {
  const tree = useResource(path);
  const [selected, setSelected] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [form] = Form.useForm();
  const points = tree.data ?? [];
  const roots = points.filter((point) => point.parent_id == null);
  const active = points.find(({ id }) => id === selected) ?? roots[0];
  const hasChildren = active && points.some((point) => point.parent_id === active.id);
  const targets = active ? points.filter((point) => point.created_by === teacherId
    && point.id !== active.id && point.parent_id !== active.id && (!hasChildren || point.parent_id == null)) : [];
  const parents = dialog === 'edit' ? roots.filter((point) => point.id !== active?.id) : roots;

  function close() {
    setDialog(null);
    setError('');
  }

  async function save(values) {
    setBusy(true);
    setError('');
    try {
      let result;
      if (dialog === 'merge') {
        result = await send(path + '/' + active.id + '/merge', 'POST', { target_id: values.target });
      } else if (dialog === 'delete') {
        await send(path + '/' + active.id, 'DELETE');
      } else {
        const editing = dialog === 'edit';
        result = await send(editing ? path + '/' + active.id : path, editing ? 'PUT' : 'POST', {
          name: values.name, aliases: (values.aliases ?? '').split(/[，,、]/).map((value) => value.trim()).filter(Boolean),
          parent_id: values.parent_id || null,
        });
      }
      setSelected(result?.id ?? active.parent_id ?? null);
      close();
      tree.reload();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  function open(kind) {
    form.resetFields();
    if (kind === 'edit') form.setFieldsValue({
      name: active.name, aliases: active.aliases.join('、'), parent_id: active.parent_id ?? 0,
    });
    setDialog(kind);
  }

  function pointButton(point) {
    return <Button key={point.id} aria-pressed={active?.id === point.id}
      onClick={() => setSelected(point.id)}>{point.name}</Button>;
  }

  const label = dialog === 'merge' ? '确认合并' : dialog === 'edit' ? '保存修改' : '创建知识点';
  return <WorkspaceView title="知识点" description="维护两级知识点，归类用于题库筛选和学情统计。"
    footer={<Button type="primary" onClick={() => open('create')}>创建知识点</Button>}>
    <Resource resource={tree}>{() => <>
      <WorkspacePanel title="知识点树">
        {roots.length ? <div className="workspace-topic-tree">{roots.map((root) => {
          const children = points.filter((point) => point.parent_id === root.id);
          return <div key={root.id}>
            {pointButton(root)}
            {children.length > 0 && <div className="workspace-topic-children">{children.map(pointButton)}</div>}
          </div>;
        })}</div> : <p className="workspace-module-empty">还没有知识点，请先创建。</p>}
      </WorkspacePanel>
      {active && <WorkspacePanel title={active.name}>
        <p>别名：{active.aliases.join('、') || '暂无'}</p>
        <p>本人关联题目：{active.question_count} 道</p>
        {active.created_by === teacherId && <div className="workspace-module-toolbar">
          <Button onClick={() => open('edit')}>修改知识点</Button>
          <Button onClick={() => open('merge')}>合并到…</Button>
          <Button danger onClick={() => open('delete')}>删除知识点</Button>
        </div>}
      </WorkspacePanel>}
    </>}</Resource>
    <WorkspaceDialog open={Boolean(dialog) && dialog !== 'delete'} forceRender
      title={dialog === 'merge' ? '合并知识点' : dialog === 'edit' ? '修改知识点' : label}
      footer={null} keyboard={!busy} onCancel={() => { if (!busy) close(); }}>
      <Form form={form} layout="vertical" requiredMark={false} disabled={busy} onFinish={save}>
        {dialog !== 'delete' && error && <Alert type="error" title={error} role="alert" />}
        {dialog === 'merge' ? <>
          <p>源知识点的别名、关联题目和下级将迁入目标。</p>
          <Form.Item name="target" label="合并目标" rules={[{ required: true, message: '请选择合并目标' }]}>
            <Select placeholder={targets.length ? '选择知识点' : '暂无可合并的知识点'}
              options={targets.map((point) => ({ value: point.id, label: point.name }))} />
          </Form.Item>
        </> : <>
          <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: '请填写名称' }]}><Input /></Form.Item>
          <Form.Item name="aliases" label="别名"><Input /></Form.Item>
          <Form.Item name="parent_id" label="上级" initialValue={0}>
            <Select disabled={dialog === 'edit' && hasChildren}
              options={[{ value: 0, label: '无上级' }, ...parents.map((point) => ({ value: point.id, label: point.name }))]} />
          </Form.Item>
        </>}
        <div className="question-bank-dialog-actions">
          <Button onClick={close}>取消</Button>
          <Button type="primary" htmlType="submit" loading={busy} disabled={dialog === 'merge' && !targets.length}>{label}</Button>
        </div>
      </Form>
    </WorkspaceDialog>
    {dialog === 'delete' && <WorkspaceDialog open title="删除知识点" okText="删除知识点" cancelText="取消"
      confirmLoading={busy} keyboard={!busy} okButtonProps={{ danger: true }} cancelButtonProps={{ disabled: busy }}
      onCancel={close} onOk={() => save()}>
      {error && <Alert type="error" title={error} role="alert" />}
      <p>确定删除「{active.name}」？删除后无法恢复。</p>
    </WorkspaceDialog>}
  </WorkspaceView>;
}
