import React, { useEffect, useRef, useState } from 'react';
import { Button, Card, ConfigProvider, Empty, Form, Input, Select, Space, Table, Tag } from 'antd';
import { examLayout, pageOptions, Resource, useResource } from './exam-ui.jsx';

import WorkspaceIcon from './WorkspaceIcon.jsx';
import { workspaceTheme } from './workspace-layout.jsx';

const roles = { admin: '管理员', teacher: '教师', student: '学生' };
const statuses = {
  pending: ['待作答', 'default'],
  in_progress: ['作答中', 'blue'],
  submitted: ['已交卷，待判分', 'orange'],
  graded: ['已判分', 'green'],
};
const nameColumn = { title: '姓名', dataIndex: 'name' };
const accountColumn = { title: '账号', dataIndex: 'username' };
const scoreLabel = (score) => score == null ? '—' : score.toFixed(1);
const timeLabel = (time) => time ? new Date(time).toLocaleString('zh-CN') : '—';
const resultLabel = (correct) => correct == null ? '尚未复习' : correct ? '答对' : '答错';

function PagedTable({ url, columns, empty, rowKey = 'id' }) {
  const [page, setPage] = useState(1);
  const resource = useResource(url + (url.includes('?') ? '&' : '?') + 'page=' + page);
  return <Resource resource={resource}>{({ items, total }) => <Table
    rowKey={rowKey} columns={columns} dataSource={items} scroll={{ x: 'max-content' }}
    pagination={pageOptions(page, total, setPage)} locale={{ emptyText: empty }}
  />}</Resource>;
}

const resultColumns = [
  { title: '学生', dataIndex: 'student_name' },
  { title: '作答状态', dataIndex: 'status', render: (status) => {
    const [label, color] = statuses[status];
    return <Tag color={color}>{label}</Tag>;
  } },
  { title: '总分', dataIndex: 'score', render: scoreLabel },
  { title: '交卷时间', dataIndex: 'submitted_at', render: timeLabel },
  { title: '判分时间', dataIndex: 'graded_at', render: timeLabel },
];

function focusResults(heading) {
  heading?.focus({ preventScroll: true });
  heading?.scrollIntoView({ block: 'start' });
}

function ClassDetails({ classroom }) {
  const classUrl = '/api/admin/classes/' + classroom.id;
  const [paper, setPaper] = useState(null);
  const [rosterPage, setRosterPage] = useState(1);
  const resultsHeading = useRef(null);
  const roster = useResource(classUrl + '?page=' + rosterPage);

  useEffect(() => {
    focusResults(resultsHeading.current);
  }, [paper]);

  function openResults(item) {
    if (paper?.id === item.id) focusResults(resultsHeading.current);
    else setPaper(item);
  }

  const examColumns = [
    { title: '考试', dataIndex: 'name' },
    { title: '发布人', dataIndex: 'publisher_name' },
    { title: '最近发卷时间', dataIndex: 'published_at', render: timeLabel },
    { title: '成绩', render: (_, item) => <Button type="link" onClick={() => openResults(item)}>
      查看成绩 · {item.name}
    </Button> },
  ];

  return <Space orientation="vertical" style={{ width: '100%' }}>
    <Card title="当前学生名单">
      <Resource resource={roster}>{({ classroom: info, items, total }) => <>
        <p>带班教师：{info.teacher_name ?? '—'}</p>
        <Table rowKey="id" columns={[nameColumn, accountColumn]} dataSource={items}
          pagination={pageOptions(rosterPage, total, setRosterPage)}
          locale={{ emptyText: '该班还没有学生' }} />
      </>}</Resource>
    </Card>
    {paper && <Card title={<h3 ref={resultsHeading} tabIndex={-1} style={{ margin: 0 }}>
      成绩 · {paper.name}
    </h3>}>
      <PagedTable key={paper.id} url={classUrl + '/exams/' + paper.id + '/results'}
        columns={resultColumns} empty="该班这次考试没有作答记录" />
    </Card>}
    <Card title="已发布考试">
      <PagedTable url={classUrl + '/exams'} columns={examColumns} empty="该班还没有已发布考试" />
    </Card>
  </Space>;
}

function Classes({ classes }) {
  const [selected, setSelected] = useState(null);
  if (selected) return <>
    <Button onClick={() => setSelected(null)}>返回班级列表</Button>
    <h2>{selected.name}</h2>
    <ClassDetails key={selected.id} classroom={selected} />
  </>;

  return <Card title="班级列表">
    <Table rowKey="id" dataSource={classes} pagination={{ pageSize: 20, showSizeChanger: false }}
      locale={{ emptyText: '当前没有班级' }} columns={[
        { title: '班级', dataIndex: 'name', render: (name, classroom) => (
          <Button type="link" onClick={() => setSelected(classroom)}>{name}</Button>
        ) },
      ]} />
  </Card>;
}

const scoreColumns = [
  { title: '考试', dataIndex: 'name' },
  { title: '成绩', dataIndex: 'score', render: scoreLabel },
  { title: '判分时间', dataIndex: 'graded_at', render: timeLabel },
];

const practiceColumns = [
  { title: '题目编号', dataIndex: 'question_id' },
  { title: '结果', dataIndex: 'correct', render: resultLabel },
  { title: '题目难度', dataIndex: 'difficulty' },
  { title: '作答时间', dataIndex: 'answered_at', render: timeLabel },
];

const reviewColumns = [
  { title: '题目编号', dataIndex: 'question_id' },
  { title: '最近一次复习结果', dataIndex: 'correct', render: resultLabel },
  { title: '最近复习时间', dataIndex: 'answered_at', render: timeLabel },
  { title: '当前任务', render: (_, row) => {
    if (row.level == null) return '—';
    if (row.due_at == null) return '已出队';
    return '第 ' + row.level + ' 级 · ' + new Date(row.due_at).toLocaleDateString('zh-CN') + ' 到期';
  } },
];

function StudentDetails({ studentId }) {
  const url = '/api/admin/students/' + studentId;
  const detail = useResource(url);

  return <Resource resource={detail}>{({ student, report }) => <>
    <h2>{student.name} · 学习记录</h2>
    {student.class_name && <p>当前班级：{student.class_name}</p>}
    <Space orientation="vertical" style={{ width: '100%' }}>
      <Card title="学情摘要">
        {report.has_records ? <>
          <p>掌握度：{report.has_mastery ? report.mastery.toFixed(1) + '%' : '还没有足够的作答记录'}</p>
          <p>待复习：{report.due_count} 道</p>
          <div>弱项：{report.weak_points.length ? report.weak_points.map((point) => (
            <Tag key={point.id}>{point.name} · {(point.error_rate * 100).toFixed(1)}%</Tag>
          )) : '暂未发现有足够作答记录的弱项'}</div>
        </> : <Empty description="还没有学习记录" />}
      </Card>
      <Card title="最近五次成绩">
        <Table rowKey="id" columns={scoreColumns} dataSource={report.scores} pagination={false}
          scroll={{ x: 'max-content' }} locale={{ emptyText: '还没有已判分成绩' }} />
      </Card>
      <Card title="练习记录" role="region" aria-label="练习记录">
        <PagedTable url={url + '/practice'} columns={practiceColumns} empty="还没有练习记录" />
      </Card>
      <Card title="当前复习任务与最近复习结果">
        <PagedTable url={url + '/review'} columns={reviewColumns} rowKey="question_id"
          empty="还没有复习任务或复习结果" />
      </Card>
    </Space>
  </>}</Resource>;
}

function People({ classes }) {
  const [filters, setFilters] = useState({});
  const [studentId, setStudentId] = useState(null);
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value) params.set(key, value);
  }
  const columns = [
    { ...nameColumn, render: (name, person) => person.role === 'student'
      ? <Button type="link" onClick={() => setStudentId(person.id)}>{name}</Button> : name },
    accountColumn,
    { title: '角色', dataIndex: 'role', render: (role) => roles[role] },
    { title: '当前班级归属', render: (_, person) => person.class_name ?? person.teaching_classes ?? '—' },
  ];

  return <>
    <Card title="人员列表" hidden={studentId != null}>
      <Form layout="inline" initialValues={filters} onFinish={setFilters} style={{ marginBottom: 16, rowGap: 12 }}>
        <Form.Item name="name" label="姓名"><Input allowClear /></Form.Item>
        <Form.Item name="role" label="角色">
          <Select allowClear placeholder="全部角色" style={{ minWidth: 120 }}
            options={Object.entries(roles).map(([value, label]) => ({ value, label }))} />
        </Form.Item>
        <Form.Item name="class_id" label="班级">
          <Select allowClear placeholder="全部班级" style={{ minWidth: 140 }}
            options={classes.map(({ id, name }) => ({ value: id, label: name }))} />
        </Form.Item>
        <Button type="primary" htmlType="submit">查询</Button>
      </Form>
      <PagedTable key={params.toString()} url={'/api/admin/people' + (params.size ? '?' + params : '')}
        columns={columns} empty="没有符合条件的人员" />
    </Card>
    {studentId != null && <>
      <Button onClick={() => setStudentId(null)}>返回人员列表</Button>
      <StudentDetails key={studentId} studentId={studentId} />
    </>}
  </>;
}

const sections = [['classes', '班级', 'home'], ['people', '人员', 'report']];

export default function AdminPage({ user, signOut }) {
  const classes = useResource('/api/classes');
  const [section, setSection] = useState('classes');
  const [openedPeople, setOpenedPeople] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const title = sections.find(([key]) => key === section)[1];

  return <ConfigProvider theme={workspaceTheme} button={{ autoInsertSpace: false }}>
    <div className="teacher-workspace admin-workspace" data-menu={menuOpen}>
      <header className="workspace-mobile">
        <Button aria-label="功能菜单" aria-expanded={menuOpen} type="text" icon={<WorkspaceIcon name="menu" />}
          onClick={() => setMenuOpen(!menuOpen)} />
        <strong>ChemAIagent</strong>
      </header>
      <aside className="workspace-sidebar" aria-label="后台功能">
        <header className="workspace-brand">
          <span className="workspace-brandmark"><WorkspaceIcon name="logo" /></span><strong>ChemAIagent</strong>
        </header>
        <nav aria-label="管理后台">
          {sections.map(([key, label, icon]) => <Button key={key} type="text" icon={<WorkspaceIcon name={icon} />}
            aria-current={section === key ? 'page' : undefined} onClick={() => {
              setSection(key);
              setMenuOpen(false);
              if (key === 'people') setOpenedPeople(true);
            }}>{label}</Button>)}
        </nav>
        <footer><span className="workspace-avatar" aria-hidden="true">管</span>
          <span className="workspace-account"><strong>{user.name}</strong><small>管理员</small></span>
          <Button type="text" onClick={signOut}>退出登录</Button>
        </footer>
      </aside>
      <section className="workspace-right" aria-label="管理查询">
        <header className="workspace-content-bar"><strong>{title}</strong></header>
        <div className="workspace-content"><main style={examLayout}>
          <h1>管理员查询</h1>
          <Resource resource={classes}>{(items) => <>
            <div hidden={section !== 'classes'}><Classes classes={items} /></div>
            {openedPeople && <div hidden={section !== 'people'}><People classes={items} /></div>}
          </>}</Resource>
        </main></div>
      </section>
    </div>
  </ConfigProvider>;
}
