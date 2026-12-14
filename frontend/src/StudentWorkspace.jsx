import React, { cloneElement, useEffect, useState } from 'react';
import { Button, ConfigProvider } from 'antd';
import { Link, useLocation } from 'react-router';
import ChatPage from './ChatPage.jsx';
import WorkspaceIcon from './WorkspaceIcon.jsx';
import { Separator, usePaneSizes, workspaceTheme } from './workspace-layout.jsx';

const menu = [
  ['exams', '考试', 'paper'], ['questions', '题库', 'bank'], ['review', '复习', 'tag'],
  ['practice', '练习', 'home'], ['report', '报告', 'report'],
];

export default function StudentWorkspace({ path, user, signOut, children }) {
  const location = useLocation();
  const chatRoute = path === '/student/chat';
  const view = menu.find(([key]) => path === '/student/' + key)?.[0] ?? 'exams';
  const title = menu.find(([key]) => key === view)[1];
  const [mobile, setMobile] = useState(chatRoute ? 'chat' : 'content');
  const [menuOpen, setMenuOpen] = useState(false);
  const [takingExam, setTakingExam] = useState(false);
  const [tutorRequest, setTutorRequest] = useState(null);
  const { left, middle, collapsed, setCollapsed, resize } = usePaneSizes('student-workspace-widths:' + user.id);
  const focused = view === 'exams' && takingExam;

  function showPane(pane) {
    setMobile(pane);
    setMenuOpen(false);
  }

  function askTutor(prompt) {
    showPane('chat');
    setTutorRequest({ ...prompt });
  }

  useEffect(() => {
    if (chatRoute) {
      askTutor(location.state);
    } else {
      showPane('content');
    }
  }, [location, chatRoute]);

  let content = children;
  if (view === 'exams') content = cloneElement(children, { onFocusMode: setTakingExam });
  if (view === 'practice' || view === 'review') content = cloneElement(children, { onAskTutor: askTutor });

  return <ConfigProvider theme={workspaceTheme} button={{ autoInsertSpace: false }}>
    <div className={'teacher-workspace student-workspace' + (collapsed ? ' workspace-collapsed' : '')}
      data-mobile={focused ? 'content' : mobile} data-menu={!focused && menuOpen} data-exam-focus={focused}
      style={{ '--left-pane': left + 'px', '--middle-pane': middle + 'px' }}>
      <header className="workspace-mobile">
        {!focused && <Button aria-label="功能菜单" type="text" icon={<WorkspaceIcon name="menu" />}
          onClick={() => setMenuOpen(!menuOpen)} />}
        <strong>ChemAIagent</strong>
        {!focused && <>
          <Button aria-pressed={mobile === 'chat'} onClick={() => askTutor()}>对话</Button>
          <Button aria-pressed={mobile === 'content'} onClick={() => showPane('content')}>内容</Button>
        </>}
      </header>
      <aside className="workspace-sidebar" aria-label="学生功能">
        <header className="workspace-brand">
          <span className="workspace-brandmark"><WorkspaceIcon name="logo" /></span><strong>ChemAIagent</strong>
          {!focused && <Button aria-label={collapsed ? '展开侧栏' : '收起侧栏'} type="text"
            icon={<WorkspaceIcon name="panel" />} onClick={() => setCollapsed(!collapsed)} />}
        </header>
        {!focused && <nav aria-label="学习工作台">
          {menu.map(([key, label, icon]) => <Link key={key} to={'/student/' + key} aria-label={label}
            aria-current={view === key ? 'page' : undefined} onClick={() => showPane('content')}>
            <WorkspaceIcon name={icon} /><span>{label}</span>
          </Link>)}
        </nav>}
        <footer><span className="workspace-avatar" aria-hidden="true">学</span>
          <span className="workspace-account"><strong>{user.name}</strong><small>学生</small></span>
          {!focused && <Button type="text" onClick={signOut}>退出登录</Button>}
        </footer>
      </aside>
      {!focused && <Separator width={left} minimum={185} label="调整左栏宽度" disabled={collapsed}
        onResize={(value) => resize(0, value)} />}
      <section className="workspace-chat-pane" aria-label="对话" hidden={focused}>
        <ChatPage workspace tutorRequest={tutorRequest} onFocusChat={() => askTutor()}
          onPractice={() => showPane('content')} />
      </section>
      {!focused && <Separator width={middle} minimum={315} label="调整对话和内容宽度"
        onResize={(value) => resize(1, value)} />}
      <section className="workspace-right" aria-label="学习内容">
        <header className="workspace-content-bar">
          <strong>{focused ? '专注作答' : title}</strong>
        </header>
        <div className="workspace-content" key={view}>{content}</div>
      </section>
    </div>
  </ConfigProvider>;
}
