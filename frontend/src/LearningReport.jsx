import React from 'react';
import { Card, Empty, Space, Statistic, Tag } from 'antd';
import { Link, useSearchParams } from 'react-router';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { examLayout, Resource, useResource } from './exam-ui.jsx';
import { WorkspaceMetrics, WorkspacePanel, WorkspaceTable, WorkspaceView } from './WorkspaceView.jsx';

const dateLabel = (value) => new Date(value).toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' });

function Scores({ scores, color = '#1677ff' }) {
  return <Card title="最近五次成绩">
    {!scores.length ? <Empty description="还没有已判分成绩" /> :
      <div style={{ height: 240 }}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={scores.map((row) => ({ ...row, date: dateLabel(row.graded_at) }))}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="date" />
            <YAxis domain={[0, 100]} />
            <Tooltip labelFormatter={(_, items) => items?.[0]?.payload.name}
              formatter={(score) => [Number(score).toFixed(1), '成绩']} />
            <Line type="monotone" dataKey="score" stroke={color} />
          </LineChart>
        </ResponsiveContainer>
      </div>}
    {!!scores.length && <p>最近一次：{scores.at(-1).name} · {scores.at(-1).score.toFixed(1)} 分</p>}
  </Card>;
}

export default function LearningReport({ teacher }) {
  const [params] = useSearchParams();
  const classId = params.get('classId');
  const studentId = params.get('studentId');
  const url = teacher
    ? '/api/teacher/classes/' + encodeURIComponent(classId) + '/students/' + encodeURIComponent(studentId) + '/report'
    : '/api/student/report';
  const hasSelection = !teacher || Boolean(classId && studentId);
  const resource = useResource(hasSelection ? url : null);

  if (teacher) {
    const paperId = params.get('paperId');
    const studentsPage = params.get('students_page');
    const back = '/teacher/class?' + new URLSearchParams({
      ...(classId ? { classId } : {}), ...(paperId ? { paperId } : {}), tab: 'knowledge',
      ...(studentsPage ? { students_page: studentsPage } : {}),
    });
    const footer = <Link className="workspace-outline-link" to={back}>返回班级报告</Link>;
    return <WorkspaceView title="学情报告" footer={footer}
      description={resource.data && resource.data.student_name + ' · ' + resource.data.class_name}>
      {hasSelection ? <Resource resource={resource}>{({ scores, weak_points, mastery, has_mastery, due_count }) => <>
      <WorkspacePanel title="本班考试学情" detail="仅统计本人在本班发布的考试">
        <WorkspaceMetrics label="学情指标" items={[
          ['掌握度', has_mastery ? mastery.toFixed(1) + '%' : '还没有足够的作答记录'],
          ['本班考试错题待复习', due_count + ' 道'],
        ]} />
        <h3>弱项</h3>
        {weak_points.length ? <Space wrap>{weak_points.map((point) =>
          <Tag key={point.id}>{point.name} · {(point.error_rate * 100).toFixed(1)}%</Tag>)}</Space>
          : <p className="workspace-module-empty">暂未发现有足够作答记录的弱项</p>}
      </WorkspacePanel>
      <WorkspacePanel title="最近五次成绩">
        {scores.length ? <>
          <WorkspaceTable headings={['考试', '成绩']} rows={scores.map((row) => [row.id, row.name, row.score.toFixed(1)])} />
          <p>最近一次：{scores.at(-1).name} · {scores.at(-1).score.toFixed(1)} 分</p>
        </> : <p className="workspace-module-empty">还没有已判分成绩</p>}
      </WorkspacePanel></>}</Resource> : <p className="workspace-module-empty">请先在班级报告中选择学生。</p>}
    </WorkspaceView>;
  }

  return <main style={examLayout}>
    <h1>学情报告</h1>
    <Resource resource={resource}>{(report) => report.has_records ? <Space orientation="vertical" style={{ width: '100%' }}>
          <Card title="个人弱项">
            {report.weak_points.length ? report.weak_points.map((point) =>
              <Tag key={point.id} color={point.error_rate >= 0.6 ? 'red-inverse' : 'red'}>
                {point.name} · {(point.error_rate * 100).toFixed(1)}%
              </Tag>) : <Empty description="暂未发现有足够作答记录的弱项" />}
          </Card>
          <Card title="掌握度">
            {report.has_mastery ? <Statistic value={report.mastery} precision={1} suffix="%" />
              : <p>还没有足够的作答记录</p>}
          </Card>
          <Scores scores={report.scores} />
          <Card title="待复习"><Space><span>{report.due_count} 道待复习题</span><Link to="/student/review">去复习</Link></Space></Card>
        </Space> : <Empty description="还没有学习记录"><Link to="/student/practice">先做几道题</Link></Empty>}
    </Resource>
  </main>;
}
