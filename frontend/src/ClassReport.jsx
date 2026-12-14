import React from 'react';
import { Button, Pagination, Select } from 'antd';
import { Link, useSearchParams } from 'react-router';
import { pageOptions, Resource, useResource } from './exam-ui.jsx';
import { WorkspaceMetrics, WorkspacePanel, WorkspaceTable, WorkspaceView } from './WorkspaceView.jsx';

const percent = (value) => (100 * value).toFixed(1) + '%';
const statusLabels = { pending: '待作答', in_progress: '作答中', submitted: '已交卷', graded: '已判分' };

const pageKeys = {
  exams_page: '考试选项', participants_page: '作答状态', questions_page: '逐题正确率',
  points_page: '知识点错误率', students_page: '学生摘要',
};

function ReportPagination({ label, page, total, onChange }) {
  const lastPage = Math.max(1, Math.ceil(total / 20));
  if (page > lastPage) return <Button onClick={() => onChange(lastPage)}>返回第 {lastPage} 页</Button>;
  if (lastPage === 1) return null;
  return <nav aria-label={label + '分页'}>
    <Pagination size="small" className="workspace-module-pagination" {...pageOptions(page, total, onChange)} />
  </nav>;
}

function ExamSection({ exam, pager }) {
  return <>
    <WorkspacePanel title="提交情况">
      <WorkspaceMetrics label="提交情况" items={[
        ['已交卷', exam.submitted], ['作答中', exam.in_progress], ['还没开始', exam.pending],
      ]} />
      {exam.participants.items.length ? <WorkspaceTable headings={['学生', '作答状态']}
        rows={exam.participants.items.map((student) => [student.id, student.name, statusLabels[student.status]])} />
        : <p className="workspace-module-empty">本页没有作答记录</p>}
      {pager('participants_page', exam.participants)}
    </WorkspacePanel>
    <WorkspacePanel title="逐题正确率">
      {exam.has_graded ? (exam.questions.items.length
        ? <WorkspaceTable headings={['题目', '正确率', '已判分作答']} rows={exam.questions.items.map((item) =>
          [item.id, item.position + '. ' + item.stem, item.correct_rate == null ? '暂无' : percent(item.correct_rate), item.graded_count])} />
        : <p className="workspace-module-empty">本页没有题目</p>)
        : <p className="workspace-module-empty">还没有已判分作答</p>}
      {pager('questions_page', exam.questions)}
    </WorkspacePanel>
  </>;
}

function KnowledgeSection({ report, classId, paperId, studentsPage, pager }) {
  return <>
    <WorkspacePanel title="班级知识点错误率" detail={'考试 ' + report.exam_count + ' 次'}>
      {report.knowledge_points.items.length ? <div className="workspace-report-rates">
        {report.knowledge_points.items.map((item) => <div key={item.id}>
          <span>{item.name}</span>
          <meter min={0} max={1} value={item.error_rate} aria-label={item.name + '错误率'} />
          <span>{percent(item.error_rate)}</span>
        </div>)}
      </div> : <p className="workspace-module-empty">
        {report.knowledge_points.total ? '本页没有知识点' : '还没有可统计的知识点作答'}
      </p>}
      {pager('points_page', report.knowledge_points)}
    </WorkspacePanel>
    <WorkspacePanel title="学生摘要">
      {report.students.items.length ? <WorkspaceTable headings={['姓名', '最近分数', '错题数']}
        rows={report.students.items.map((student) => [
          student.id,
          student.can_drill_down ? <Link to={'/student/report?' + new URLSearchParams({
            classId, studentId: student.id, ...(paperId ? { paperId } : {}),
            ...(studentsPage > 1 ? { students_page: studentsPage } : {}),
          })}>{student.name}</Link> : student.name + '（已转班）',
          student.score == null ? '未有已判分成绩' : student.score.toFixed(1), student.wrong_count,
        ])} /> : <p className="workspace-module-empty">{report.students.total ? '本页没有学生' : '该班还没有学生'}</p>}
      {pager('students_page', report.students)}
    </WorkspacePanel>
  </>;
}

function Classroom({ classId, selectedPaper, options, view, params, setParams }) {
  const pages = Object.fromEntries(Object.keys(pageKeys).map((key) => {
    const page = Number(params.get(key));
    return [key, Number.isInteger(page) && page >= 1 && page <= 100000000 ? page : 1];
  }));
  const query = new URLSearchParams({ view, ...(selectedPaper ? { paper_id: selectedPaper } : {}),
    exams_page: pages.exams_page, ...(view === 'exam'
      ? { participants_page: pages.participants_page, questions_page: pages.questions_page }
      : { points_page: pages.points_page, students_page: pages.students_page }) });
  const report = useResource('/api/teacher/classes/' + encodeURIComponent(classId) + '/report?' + query);
  const currentPaper = selectedPaper || report.data?.selected_exam;

  function update({ classId: nextClass = classId, paperId = currentPaper, tab = view, pageKey, page }) {
    const next = new URLSearchParams({ classId: nextClass, ...(paperId ? { paperId } : {}),
      ...(tab === 'knowledge' ? { tab } : {}) });
    if (String(nextClass) === String(classId)) {
      for (const [key, current] of Object.entries(pages)) {
        if (String(paperId) !== String(currentPaper) && ['participants_page', 'questions_page'].includes(key)) continue;
        const value = key === pageKey ? page : current;
        if (value > 1) next.set(key, value);
      }
    }
    setParams(next);
  }

  const pager = (key, data) => <ReportPagination label={pageKeys[key]} page={pages[key]} total={data.total}
    onChange={(page) => update({ pageKey: key, page })} />;

  return <>
    <div className="workspace-module-toolbar">
      <Select aria-label="班级" value={Number(classId)}
        options={options.map(({ id, name }) => ({ value: id, label: name }))}
        onChange={(id) => update({ classId: id, paperId: null })} />
      {report.data?.selected_exam != null && <>
        <Select aria-label="考试" value={report.data.selected_exam}
          labelRender={() => report.data.selected_exam_name}
          options={report.data.exams.items.map(({ id, name }) => ({ value: id, label: name }))}
          onChange={(paperId) => update({ paperId })} />
        {pager('exams_page', report.data.exams)}
      </>}
    </div>
    <div className="workspace-module-toolbar" role="tablist" aria-label="报告视图">
      <Button role="tab" aria-selected={view === 'exam'} onClick={() => update({ tab: 'exam', paperId: currentPaper })}>按考试</Button>
      <Button role="tab" aria-selected={view === 'knowledge'} onClick={() => update({ tab: 'knowledge', paperId: currentPaper })}>按知识点</Button>
    </div>
    <Resource resource={report}>{(data) => <div role="tabpanel" aria-label={view === 'exam' ? '按考试' : '按知识点'}>
      {!data.exam_count ? <div className="workspace-module-empty">还没有考试记录。 <Link className="workspace-outline-link" to="/teacher/exams">去发布试卷</Link></div>
        : view === 'exam' ? <ExamSection exam={data.exam} pager={pager} />
          : <KnowledgeSection report={data} classId={classId} paperId={currentPaper} studentsPage={pages.students_page} pager={pager} />}
    </div>}</Resource>
  </>;
}

export default function ClassReport() {
  const [params, setParams] = useSearchParams();
  const classes = useResource('/api/classes');
  const selectedPaper = params.get('paperId');
  const selectedClass = params.get('classId');
  const view = params.get('tab') === 'knowledge' ? 'knowledge' : 'exam';
  const paper = useResource(selectedPaper && !selectedClass ? '/api/teacher/exams/' + encodeURIComponent(selectedPaper) : null);

  function renderClass(rows, publishedClassIds) {
    const options = publishedClassIds ? rows.filter(({ id }) => publishedClassIds.includes(id)) : rows;
    if (!options.length) return <p className="workspace-module-empty">
      {publishedClassIds ? '该试卷还没有可查看的班级结果' : '当前还没有带班'}
    </p>;
    return <Classroom classId={selectedClass || options[0].id} selectedPaper={selectedPaper}
      options={options} view={view} params={params} setParams={setParams} />;
  }

  return <WorkspaceView title="班级报告" description="查看提交情况、逐题正确率和知识点错误率。">
    <Resource resource={classes}>{(rows) => selectedPaper && !selectedClass
      ? <Resource resource={paper}>{(published) => renderClass(rows, published.published_class_ids ?? [])}</Resource>
      : renderClass(rows)}
    </Resource>
  </WorkspaceView>;
}
