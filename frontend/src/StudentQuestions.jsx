import React, { useEffect, useState } from 'react';
import { Alert, Button, Card, Empty, Form, Input, Pagination, Space, Spin, Tag } from 'antd';
import { request } from './api.js';
import { examLayout, pageOptions } from './exam-ui.jsx';

const types = { single: '单选题', multiple: '多选题', fill: '单空填空题' };
const questionText = { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' };

export default function StudentQuestions() {
  const [keyword, setKeyword] = useState('');
  const [query, setQuery] = useState({ keyword: '', page: 1 });
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');

  function load(nextQuery) {
    setResult(null);
    setError('');
    setQuery({ ...nextQuery });
  }

  useEffect(() => {
    let active = true;
    request('/api/student/questions?' + new URLSearchParams(query)).then(
      (data) => {
        if (!active) return;
        const { pageSize } = pageOptions(query.page, data.total);
        const lastPage = Math.max(1, Math.ceil(data.total / pageSize));
        if (query.page > lastPage) {
          setQuery({ ...query, page: lastPage });
          return;
        }
        setResult(data);
      },
      (failure) => { if (active) setError(failure.message); },
    );
    return () => { active = false; };
  }, [query]);

  return <main style={examLayout}>
    <h1>题库</h1>
    <Form layout="inline" onFinish={() => load({ keyword: keyword.trim(), page: 1 })}>
      <Form.Item>
        <Input aria-label="题干关键词" placeholder="输入题干关键词" value={keyword}
          onChange={(event) => setKeyword(event.target.value)} allowClear />
      </Form.Item>
      <Button htmlType="submit" type="primary">搜索</Button>
    </Form>
    <Space orientation="vertical" style={{ width: '100%', marginTop: 16 }}>
      {!result && !error && <span role="status"><Spin size="small" /> 正在加载题目</span>}
      {error && <Alert type="error" title={error} action={<Button onClick={() => load(query)}>重试</Button>} />}
      {result?.items.length === 0 && <Empty description="没有匹配的题目" />}
      {result?.items.map(({ stem, type, options }, index) => <Card key={index}
        title={<div style={questionText}>{stem}</div>}
        extra={<Tag>{types[type]}</Tag>}>
        {options.length > 0 && <ol type="A" style={{ ...questionText, marginBottom: 0 }}>
          {options.map((option, optionIndex) => <li key={optionIndex}>{option}</li>)}
        </ol>}
      </Card>)}
      {result && <Pagination hideOnSinglePage
        {...pageOptions(query.page, result.total, (page) => load({ ...query, page }))} />}
    </Space>
  </main>;
}
