import React, { useEffect, useState } from 'react';
import { Alert, Button, Checkbox, InputNumber, Modal, Spin } from 'antd';
import { send, useResource } from './exam-ui.jsx';

export default function QuestionClassification({ question, onClose, onSaved }) {
  const url = '/api/questions/' + question.id + '/classification';
  const points = useResource('/api/teacher/knowledge');
  const previous = useResource(url);
  const [selected, setSelected] = useState(null);
  const [weights, setWeights] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!previous.data) return;
    setSelected(previous.data.map((link) => link.knowledge_point_id));
    setWeights(Object.fromEntries(previous.data.map((link) => [link.knowledge_point_id, link.weight])));
  }, [previous.data]);
  const loadError = points.error || previous.error;

  async function save() {
    setBusy(true);
    setError('');
    try {
      await send(url, 'PUT', { links: selected.map((id) => ({
        knowledge_point_id: id, weight: weights[id] ?? 1,
      })) });
      onSaved();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return <Modal open centered width={500} closable={false} mask={{ closable: false }} keyboard={!busy}
    className="question-bank-dialog" title="调整知识点" okText="保存归类" cancelText="取消" confirmLoading={busy}
    cancelButtonProps={{ disabled: busy }}
    okButtonProps={{ disabled: !selected || !points.data || Boolean(loadError)
      || selected.some((id) => id in weights && !(weights[id] > 0)) }}
    onOk={save} onCancel={onClose}>
    <p>选择要关联的知识点，并设置各自权重。</p>
    {(error || loadError) && <Alert type="error" title={error || loadError} role="alert"
      action={loadError && <Button onClick={() => { points.reload(); previous.reload(); }}>重试</Button>} />}
    {points.data && selected && !loadError ? points.data.map((point) => <div key={point.id} className="question-bank-topic">
      <Checkbox checked={selected.includes(point.id)} disabled={busy}
        onChange={(event) => setSelected(event.target.checked
          ? [...selected, point.id] : selected.filter((id) => id !== point.id))}>{point.name}</Checkbox>
      <InputNumber aria-label={point.name + '权重'} controls={false} disabled={busy} min={0.0001}
        value={point.id in weights ? weights[point.id] : 1}
        onChange={(weight) => setWeights((current) => ({ ...current, [point.id]: weight }))} />
    </div>) : !loadError && <Spin />}
  </Modal>;
}
