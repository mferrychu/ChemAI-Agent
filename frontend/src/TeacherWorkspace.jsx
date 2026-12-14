import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Button, ConfigProvider, Dropdown, Empty, Input, Spin, Tag } from 'antd';
import { Link, useLocation, useNavigate } from 'react-router';
import ChatPage from './ChatPage.jsx';
import QuestionBank from './QuestionBank.jsx';
import TeacherExams from './TeacherExams.jsx';
import WorkspaceProposal from './WorkspaceProposal.jsx';
import WorkspaceSelection from './WorkspaceSelection.jsx';
import WorkspaceIcon from './WorkspaceIcon.jsx';
import { WorkspaceDialog } from './WorkspaceView.jsx';
import { send, useResource } from './exam-ui.jsx';
import { localValue, remember, Separator, usePaneSizes, workspaceTheme } from './workspace-layout.jsx';

const tasksPath = '/api/teacher/tasks';
const routes = {
  selection: '/teacher', questions: '/teacher/questions', exams: '/teacher/exams',
  knowledge: '/teacher/knowledge', class: '/teacher/class', report: '/student/report',
  proposal: '/teacher/proposals',
};
const menu = [
  ['selection', '工作台', 'home'], ['questions', '题库', 'bank'], ['exams', '组卷', 'paper'],
  ['knowledge', '知识点', 'tag'], ['class', '班级报告', 'report'],
];
export default function TeacherWorkspace({ user, signOut, children }) {
  const navigate = useNavigate();
  const location = useLocation();
  const activeKey = 'teacher-workspace-task:' + user.id;
  const [active, setActive] = useState(() => localValue(activeKey, null));
  const [visited, setVisited] = useState([]);
  const [mobile, setMobile] = useState('content');
  const [menuOpen, setMenuOpen] = useState(false);
  const [localTasks, setLocalTasks] = useState({});
  const [incoming, setIncoming] = useState({});
  const [seen, setSeen] = useState({});
  const [focus, setFocus] = useState({});
  const [error, setError] = useState('');
  const [changing, setChanging] = useState(false);
  const [taskAction, setTaskAction] = useState(null);
  const [taskTitle, setTaskTitle] = useState('');
  const [taskError, setTaskError] = useState('');
  const [reloadPaper, setReloadPaper] = useState(0);
  const [paperStatus, setPaperStatus] = useState({});
  const writes = useRef(new Map());
  const activeRef = useRef(active);
  activeRef.current = active;
  const { left, middle, collapsed, setCollapsed, resize } = usePaneSizes('teacher-workspace-widths:' + user.id);
  const taskList = useResource(tasksPath);
  const legacy = location.pathname === '/student/chat';
  const view = Object.keys(routes).find((key) => routes[key] === location.pathname) ?? 'selection';
  const detail = useResource(active ? tasksPath + '/' + active : null);
  const params = new URLSearchParams(location.search);
  const urlPaper = view === 'exams' || view === 'selection' ? Number(params.get('paperId')) || null : null;
  const updatePaperStatus = useCallback((status) => {
    setPaperStatus((previous) => previous[urlPaper] === status ? previous : { ...previous, [urlPaper]: status });
  }, [urlPaper]);
  const paperId = urlPaper ?? localTasks[active]?.paper_id ?? detail.data?.paper_id ?? null;
  const activeProposal = params.get('proposal');

  useEffect(() => {
    if (!taskList.data) return;
    if (!active || !taskList.data.some((row) => row.id === active)) {
      const defaultTask = taskList.data.find((row) => row.id === 'legacy-' + user.id) ?? taskList.data[0];
      setActive(defaultTask?.id ?? null);
    }
  }, [taskList.data, active, user.id]);

  useEffect(() => {
    remember(activeKey, active);
    if (!active) return;
    setVisited((previous) => previous.includes(active) ? previous : [...previous, active]);
  }, [active, activeKey]);

  useEffect(() => {
    if (!active || !urlPaper) return;
    setLocalTasks((previous) => ({ ...previous, [active]: { ...previous[active], paper_id: urlPaper } }));
  }, [active, urlPaper]);

  function storeView(id, values) {
    const previous = writes.current.get(id) ?? Promise.resolve();
    const write = previous.catch(() => {}).then(() => send(tasksPath + '/' + id, 'PATCH', values));
    writes.current.set(id, write);
    write.catch((failure) => {
      if (activeRef.current === id) setError(failure.message);
    }).finally(() => {
      if (writes.current.get(id) === write) writes.current.delete(id);
    });
    return write;
  }

  useEffect(() => {
    if (!active || !detail.data || legacy) return;
    if (view === detail.data.view && location.search === detail.data.search && paperId === detail.data.paper_id) return;
    storeView(active, { view, search: location.search, paper_id: paperId });
  }, [active, detail.data, view, location.search, paperId, legacy]);

  async function openTask(id) {
    if (changing) return;
    setChanging(true);
    setError('');
    try {
      await writes.current.get(id);
      const row = await send(tasksPath + '/' + id, 'GET');
      setLocalTasks((previous) => ({ ...previous, [id]: row }));
      setActive(id);
      setMenuOpen(false);
      setMobile('content');
      navigate((routes[row.view] ?? routes.selection) + row.search);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setChanging(false);
    }
  }

  async function createTask() {
    if (changing) return;
    setChanging(true);
    setError('');
    try {
      const row = await send(tasksPath, 'POST', {});
      setActive(row.id);
      setLocalTasks((previous) => ({ ...previous, [row.id]: row }));
      taskList.reload();
      setMenuOpen(false);
      setMobile('chat');
      navigate(routes.selection);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setChanging(false);
    }
  }

  function showTaskAction(key, row) {
    setTaskTitle(row.title);
    setTaskError('');
    setTaskAction({ key, row });
  }

  async function confirmTaskAction() {
    const { key, row } = taskAction;
    if (changing || (key === 'rename' && !taskTitle.trim())) return;
    setChanging(true);
    setTaskError('');
    try {
      await writes.current.get(row.id)?.catch(() => {});
      if (key === 'rename') {
        const renamed = await send(tasksPath + '/' + row.id + '/title', 'PATCH', { title: taskTitle.trim() });
        setLocalTasks((previous) => ({ ...previous, [row.id]: renamed }));
      } else {
        await send(tasksPath + '/' + row.id, 'DELETE');
        setVisited((previous) => previous.filter((id) => id !== row.id));
        if (activeRef.current === row.id) {
          const next = taskList.data?.find((item) => item.id !== row.id);
          activeRef.current = next?.id ?? null;
          setActive(activeRef.current);
          setError('');
          navigate(next ? (routes[next.view] ?? routes.selection) + next.search : routes.selection);
        }
      }
      taskList.reload();
      setTaskAction(null);
    } catch (failure) {
      setTaskError(failure.message);
    } finally {
      setChanging(false);
    }
  }

  function setPaper(id, destination = 'exams') {
    if (id) setLocalTasks((previous) => ({ ...previous, [active]: { ...previous[active], paper_id: id } }));
    setFocus((previous) => ({ ...previous, [active]: null }));
    setMobile('content');
    navigate(routes[destination] + (id ? '?paperId=' + id : ''));
  }

  function putProposal(id, proposal) {
    setIncoming((previous) => ({ ...previous, [id]: {
      ...previous[id], [proposal.id]: proposal,
    } }));
  }

  const byId = { ...incoming[active] };
  for (const proposal of detail.data?.proposals ?? []) {
    const cached = byId[proposal.id];
    if (!cached || proposal.saved || (!cached.saved && cached.version <= proposal.version)) byId[proposal.id] = proposal;
  }
  const proposals = Object.values(byId);
  const proposal = proposals.find(({ id }) => id === activeProposal);
  const unseen = proposals.filter((item) => !item.saved && !seen[item.id] && item.id !== activeProposal);
  function showProposal(id) {
    setSeen((previous) => ({ ...previous, [id]: true }));
    setFocus((previous) => ({ ...previous, [active]: null }));
    detail.reload();
    setMobile('content');
    navigate(routes.proposal + '?proposal=' + id);
  }

  const currentFocus = focus[active];
  const chatFocus = {
    label: currentFocus?.label,
    paperStatus: paperStatus[paperId],
    target: { ...(paperId ? { paper_id: paperId } : {}), ...currentFocus?.target },
  };
  function chooseQuestion(id, index) {
    setFocus((previous) => ({ ...previous, [active]: id ? {
      label: '当前讨论第 ' + (index + 1) + ' 题', target: { selected_question_id: id },
    } : null }));
  }

  let content = children;
  if (view === 'questions') content = <QuestionBank />;
  if (view === 'selection') content = <WorkspaceSelection key={paperId ?? 'no-paper'} paperId={paperId} onOpen={setPaper} />;
  if (view === 'exams') content = <TeacherExams key={active + ':' + reloadPaper}
    paperId={urlPaper} currentPaperId={paperId} onPaper={setPaper} onSelectQuestion={chooseQuestion}
    onStatus={updatePaperStatus}
    onBrowse={() => setPaper(paperId, 'selection')} />;
  if (view === 'proposal') content = proposal ? <WorkspaceProposal key={proposal.id} proposal={proposal} taskId={active}
    onChange={(row) => {
      putProposal(active, row);
      setFocus((previous) => {
        const selected = previous[active];
        if (selected?.target.proposal_id !== row.id) return previous;
        return { ...previous, [active]: { ...selected, target: { ...selected.target, proposal_version: row.version } } };
      });
    }}
    onFocus={(index) => setFocus((previous) => ({ ...previous, [active]: index == null ? null : {
      label: '讨论第 ' + (index + 1) + ' 题草稿',
      target: { proposal_id: proposal.id, proposal_version: proposal.version, question_index: index },
    } }))}
    onSave={(result) => {
      putProposal(active, { ...proposal, saved: result });
      setFocus((previous) => ({ ...previous, [active]: null }));
      if (result.paper_id) setLocalTasks((previous) => ({
        ...previous, [active]: { ...previous[active], paper_id: result.paper_id },
      }));
      if (activeRef.current !== active) return;
      detail.reload();
      if (result.paper_id) {
        setReloadPaper((value) => value + 1);
        setPaper(result.paper_id);
      } else {
        navigate(routes.questions);
      }
    }} /> : <Empty description="请选择要查看的助教建议" />;

  return <ConfigProvider theme={workspaceTheme} button={{ autoInsertSpace: false }}>
    <div className={'teacher-workspace' + (collapsed ? ' workspace-collapsed' : '')}
      data-mobile={mobile} data-menu={menuOpen} style={{ '--left-pane': left + 'px', '--middle-pane': middle + 'px' }}>
      <header className="workspace-mobile">
        <Button aria-label="功能菜单" type="text" icon={<WorkspaceIcon name="menu" />} onClick={() => setMenuOpen(!menuOpen)} />
        <strong>ChemAIagent</strong>
        <Button aria-pressed={mobile === 'chat'} onClick={() => { setMobile('chat'); setMenuOpen(false); }}>对话</Button>
        <Button aria-pressed={mobile === 'content'} onClick={() => { setMobile('content'); setMenuOpen(false); }}>内容</Button>
      </header>
      <aside className="workspace-sidebar" aria-label="教师功能">
        <header className="workspace-brand">
          <span className="workspace-brandmark"><WorkspaceIcon name="logo" /></span><strong>ChemAIagent</strong>
          <Button aria-label={collapsed ? '展开侧栏' : '收起侧栏'} type="text" icon={<WorkspaceIcon name="panel" />}
            onClick={() => setCollapsed(!collapsed)} />
        </header>
        <Button className="workspace-new" block disabled={changing} onClick={createTask}
          aria-label="新建任务" icon={<WorkspaceIcon name="plus" />}><span className="workspace-new-label">新建任务</span></Button>
        <nav aria-label="教学工作">
          <span className="workspace-nav-label">教学工作</span>
          {menu.map(([key, name, icon]) => <Link key={key} to={routes[key]} aria-label={name}
            aria-current={key === view ? 'page' : undefined} onClick={() => {
              setFocus((previous) => ({ ...previous, [active]: null }));
              setMobile('content'); setMenuOpen(false);
            }}><WorkspaceIcon name={icon} /><span>{name}</span></Link>)}
        </nav>
        <div className="workspace-recent">
          <h2>最近任务</h2>
          {taskList.error && <Button onClick={taskList.reload}>重试载入任务</Button>}
          {taskList.data?.map((row) => <div key={row.id} className="workspace-recent-row">
            <Button className="workspace-task-open" type="text" title={row.title}
              icon={<WorkspaceIcon name="chat" />} aria-current={row.id === active ? 'true' : undefined}
              onClick={() => openTask(row.id)}><span className="workspace-task-title">{row.title}</span></Button>
            <Dropdown trigger={['click']} placement="bottomRight" classNames={{ menu: 'workspace-task-dropdown' }}
              menu={{ items: [
              { key: 'rename', label: '重命名' }, { key: 'delete', label: '删除任务', danger: true },
            ], onClick: ({ key }) => showTaskAction(key, row) }}>
              <Button className="workspace-task-menu" type="text" icon={<WorkspaceIcon name="more" />}
                aria-label={'管理任务：' + row.title} disabled={changing} />
            </Dropdown>
          </div>)}
        </div>
        <footer><span className="workspace-avatar" aria-hidden="true">师</span>
          <span className="workspace-account"><strong>{user.name}</strong><small>教师工作台</small></span>
          <Button type="text" onClick={signOut} aria-label="退出登录">退出登录</Button></footer>
      </aside>
      <Separator width={left} minimum={185} label="调整左栏宽度" disabled={collapsed} onResize={(value) => resize(0, value)} />
      <section className="workspace-chat-pane" aria-label="对话">
        {!active && (taskList.error
          ? <Alert type="error" showIcon title="无法加载教师对话任务" description={taskList.error}
            action={<Button onClick={taskList.reload}>重试</Button>} />
          : taskList.data ? <Empty description="暂无对话任务" /> : <Spin />)}
        {visited.map((id) => <div key={id} className="workspace-conversation" hidden={id !== active}>
          <ChatPage taskId={id} visible={id === active} focus={id === active ? chatFocus : undefined}
            taskTitle={taskList.data?.find((row) => row.id === id)?.title ?? localTasks[id]?.title}
            artifacts={id === active ? proposals : []} onOpenArtifact={showProposal}
            onProposal={putProposal} onComplete={taskList.reload} />
        </div>)}
      </section>
      <Separator width={middle} minimum={315} label="调整对话和内容宽度" onResize={(value) => resize(1, value)} />
      <section className="workspace-right" aria-label="教学内容">
        <header className="workspace-content-bar">
          <Link to={routes.selection} aria-current={view === 'selection' ? 'page' : undefined}>选题组卷</Link>
          <Link to={routes.exams + (paperId ? '?paperId=' + paperId : '')}
            aria-current={view === 'exams' && urlPaper ? 'page' : undefined}>试卷审阅</Link>
          {view === 'proposal' && proposal && <span className="workspace-proposal-tab" aria-current="page">
            {proposal.payload.kind === 'paper' ? '试卷建议' : '题目草稿'}
          </span>}
          {view === 'selection' && <span className="workspace-selection-status">已通过题目</span>}
          {view === 'exams' && urlPaper && paperStatus[urlPaper] && <span className="workspace-selection-status">
            {paperStatus[urlPaper] === 'published' ? '已发布' : '草稿'}
          </span>}
          {view === 'proposal' && proposal && <span className="workspace-selection-status">
            {proposal.saved ? '已保存' : proposal.stale ? '已过期' : proposal.payload.kind === 'paper' ? '待确认' : '未审核'}
          </span>}
        </header>
        {(error || detail.error) && <Alert type="error" title={error || detail.error} />}
        {unseen.length > 0 && <div className="workspace-updates">
          <span>助教有更新 <Tag>{unseen.length}</Tag></span>
          {unseen.map((item) => <Button key={item.id} onClick={() => showProposal(item.id)}>
            {item.stale ? '查看过期建议' : '查看建议'}
          </Button>)}
        </div>}
        <div className="workspace-content" key={location.pathname}>{content}</div>
      </section>
    </div>
    {taskAction && <WorkspaceDialog open title={taskAction.key === 'rename' ? '重命名任务' : '删除任务'}
      okText={taskAction.key === 'rename' ? '保存名称' : '删除任务'} cancelText="取消"
      confirmLoading={changing} keyboard={!changing} cancelButtonProps={{ disabled: changing }}
      okButtonProps={{ danger: taskAction.key === 'delete', disabled: taskAction.key === 'rename' && !taskTitle.trim() }}
      onCancel={() => setTaskAction(null)} onOk={confirmTaskAction}>
      {taskError && <Alert type="error" title={taskError} role="alert" />}
      {taskAction.key === 'rename' ? <div className="workspace-dialog-field">
        <label htmlFor="workspace-task-title">任务名称</label>
        <Input id="workspace-task-title" autoFocus maxLength={80} value={taskTitle} disabled={changing}
          onChange={(event) => setTaskTitle(event.target.value)} onPressEnter={confirmTaskAction} />
      </div> : <p>删除「{taskAction.row.title}」后，无法在工作台中打开这段对话和未保存的草稿。已保存的题目和试卷会保留。</p>}
    </WorkspaceDialog>}
  </ConfigProvider>;
}
