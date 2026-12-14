import React, { useEffect, useState } from 'react';
import { Alert, Button, Checkbox, Input, Radio, Spin } from 'antd';
import { request } from './api.js';

export function useResource(url) {
  const [refresh, setRefresh] = useState(0);
  const [state, setState] = useState({ url: null });
  useEffect(() => {
    if (!url) return;
    let active = true;
    request(url).then(
      (data) => { if (active) setState({ url, refresh, data }); },
      (error) => { if (active) setState({ url, refresh, error: error.message }); },
    );
    return () => { active = false; };
  }, [url, refresh]);
  const reload = () => setRefresh((value) => value + 1);
  return state.url === url && state.refresh === refresh ? { ...state, reload } : { reload };
}

export function Resource({ resource, children }) {
  if (resource.error) {
    return <Alert type="error" title={resource.error} action={<Button onClick={resource.reload}>重试</Button>} />;
  }
  return resource.data ? children(resource.data) : <Spin />;
}

export const optionLetter = (index) => String.fromCharCode(65 + index);
export const examLayout = { maxWidth: 1080, margin: '32px auto', padding: '0 24px' };
export const pageOptions = (current, total, onChange) => ({ current, total, onChange, pageSize: 20, showSizeChanger: false });
export const send = (url, method, body) => request(url, { method, body: body === undefined ? undefined : JSON.stringify(body) });

export function QuestionPreview({ question }) {
  return <>
    <p>{question.stem}</p>
    {question.options.map((option, index) => <div key={index}>{optionLetter(index)}. {option}</div>)}
  </>;
}

export function AnswerField({ question, value, onChange, index }) {
  if (question.type === 'fill') return <Input aria-label={'第 ' + (index + 1) + ' 题答案'} value={value} onChange={(event) => onChange(event.target.value)} />;
  const options = question.options.map((option, index) => {
    const value = optionLetter(index);
    return { value, label: value + '. ' + option };
  });
  return question.type === 'single'
    ? <Radio.Group options={options} value={value} onChange={(event) => onChange(event.target.value)} />
    : <Checkbox.Group options={options} value={[...value]} onChange={(values) => onChange(values.join(''))} />;
}


export function AnswerFeedback({ feedback }) {
  return <>
    <Alert type={feedback.correct ? 'success' : 'warning'} title={feedback.correct ? '答对' : '答错'} />
    <p>你的答案：{feedback.student_answer || '未作答'}</p>
    <p>标准答案：{feedback.answer}</p>
    <p>解析：{feedback.explanation || '暂无解析'}</p>
  </>;
}
