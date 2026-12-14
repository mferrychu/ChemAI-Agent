import React, { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { createRoot } from 'react-dom/client';
import { Navigate, Route, RouterProvider, Routes, createBrowserRouter, matchPath, useLocation } from 'react-router';
import { Alert, Button, Card, ConfigProvider, Form, Input, Typography } from 'antd';
import 'antd/dist/reset.css';
import { getSession, login, logout, subscribe } from './api.js';
import AdminPage from './AdminPage.jsx';
import ChatPage from './ChatPage.jsx';
import KnowledgePage from './KnowledgePage.jsx';
import ClassReport from './ClassReport.jsx';
import LearningReport from './LearningReport.jsx';
import QuestionBank from './QuestionBank.jsx';
import StudentExams from './StudentExams.jsx';
import StudentPractice from './StudentPractice.jsx';
import StudentQuestions from './StudentQuestions.jsx';
import StudentReview from './StudentReview.jsx';
import TeacherWorkspace from './TeacherWorkspace.jsx';

import StudentWorkspace from './StudentWorkspace.jsx';
import WorkspaceIcon from './WorkspaceIcon.jsx';
import { workspaceTheme } from './workspace-layout.jsx';
import './login.css';

const loginTheme = {
  ...workspaceTheme,
  components: {
    ...workspaceTheme.components,
    Button: {
      ...workspaceTheme.components.Button,
      colorPrimary: workspaceTheme.token.colorPrimaryActive,
      colorPrimaryHover: '#c43d00',
      colorPrimaryActive: '#aa3600',
      controlHeight: 46,
      colorBgContainerDisabled: '#a84417',
      colorTextDisabled: '#fff',
    },
  },
};

const loginPageStyle = {
  backgroundColor: workspaceTheme.token.colorBgLayout,
  color: workspaceTheme.token.colorText,
  fontFamily: workspaceTheme.token.fontFamily,
  '--border': workspaceTheme.token.colorBorder,
  '--primary': workspaceTheme.token.colorPrimary,
  '--soft': workspaceTheme.token.colorBgLayout,
};

const destinations = { teacher: '/teacher', student: '/student', admin: '/admin' };
function destinationFor(role, target, pages) {
  const page = pages.find(({ path }) => matchPath(path, target.pathname));
  if (page?.roles.includes(role)) return target;
  if (role === 'student' && (page?.path === '/teacher' || page?.path.startsWith('/teacher/'))) return '/student/exams';
  return destinations[role];
}

function Login() {
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function submit(values) {
    if (loading) return;
    setError('');
    setLoading(true);
    try {
      await login(values);
    } catch (error) {
      setError(error.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <ConfigProvider theme={loginTheme} button={{ autoInsertSpace: false }}>
      <main className="login-page" style={loginPageStyle}>
        <div className="login-panel">
          <div className="login-brand">
            <span className="workspace-brandmark"><WorkspaceIcon name="logo" /></span>
            <strong>ChemAIagent</strong>
          </div>
          <Card className="login-card" classNames={{ body: 'login-card-body' }}>
            <Typography.Title level={1} className="login-title">登录</Typography.Title>
            <Form layout="vertical" onFinish={submit} scrollToFirstError={{ focus: true }}>
              {error && <Alert className="login-error" type="error" title={error} />}
              <Form.Item name="username" label="账号" rules={[{ required: true, message: '请输入账号' }]}>
                <Input autoComplete="username" />
              </Form.Item>
              <Form.Item name="password" label="密码" rules={[{ required: true, message: '请输入密码' }]}>
                <Input.Password autoComplete="current-password" />
              </Form.Item>
              <Button
                type="primary"
                htmlType="submit"
                loading={loading}
                disabled={loading}
                aria-label={loading ? '登录中' : undefined}
                block
              >
                {loading ? '登录中' : '登录'}
              </Button>
            </Form>
          </Card>
        </div>
      </main>
    </ConfigProvider>
  );
}

function App() {
  const session = useSyncExternalStore(subscribe, getSession);
  const user = session?.user;
  const { pathname, search, hash, state } = useLocation();
  const signingOut = useRef(false);
  useEffect(() => {
    if (pathname === '/login') signingOut.current = false;
  }, [pathname]);
  const target = { pathname, search, hash };
  const pages = [
    { path: '/teacher', roles: ['teacher'], element: null },
    { path: '/teacher/proposals', roles: ['teacher'], element: null },
    { path: '/teacher/questions', roles: ['teacher'], element: <QuestionBank /> },
    { path: '/teacher/knowledge', roles: ['teacher'], element: <KnowledgePage teacherId={user?.id} /> },
    { path: '/teacher/class', roles: ['teacher'], element: <ClassReport /> },
    { path: '/teacher/exams', roles: ['teacher'], element: null },
    { path: '/student/chat', roles: ['student', 'teacher'], element: <ChatPage key={user?.id} /> },
    { path: '/student/report', roles: ['student', 'teacher'], element: <LearningReport teacher={user?.role === 'teacher'} /> },
    { path: '/student/exams', roles: ['student'], element: <StudentExams /> },
    { path: '/student/practice', roles: ['student'], element: <StudentPractice /> },
    { path: '/student/questions', roles: ['student'], element: <StudentQuestions /> },
    { path: '/student/review', roles: ['student'], element: <StudentReview /> },
    { path: '/student', roles: ['student'], element: <StudentExams /> },
    { path: '/admin', roles: ['admin'], element: null },
  ];
  const redirect = user
    ? <Navigate to={destinationFor(user.role, target, pages)} replace />
    : <Navigate to="/login" state={signingOut.current ? null : { target, targetState: state }} replace />;
  const loginTarget = state?.target;
  const afterLogin = loginTarget && typeof loginTarget.pathname === 'string'
    ? destinationFor(user?.role, loginTarget, pages)
    : destinations[user?.role];

  function signOut() {
    signingOut.current = true;
    logout();
  }
  const current = pages.find(({ path }) => matchPath(path, pathname));
  if (user?.role === 'teacher' && current?.roles.includes('teacher')) {
    return <TeacherWorkspace key={user.id} user={user} signOut={signOut}>{current.element}</TeacherWorkspace>;
  }

  if (user?.role === 'student' && current?.roles.includes('student')) {
    return <StudentWorkspace key={user.id} path={current.path} user={user} signOut={signOut}>
      {current.path === '/student/chat' ? <StudentExams /> : current.element}
    </StudentWorkspace>;
  }
  if (user?.role === 'admin' && current?.path === '/admin') {
    return <AdminPage key={user.id} user={user} signOut={signOut} />;
  }

  return (
    <Routes>
      <Route path="/login" element={user
        ? <Navigate to={afterLogin} state={afterLogin === loginTarget ? state?.targetState : undefined} replace />
        : <Login />} />
      {pages.map(({ path, roles, element }) => (
        <Route key={path} path={path} element={roles.includes(user?.role) ? element : redirect} />
      ))}
      <Route path="*" element={<Navigate to={destinations[user?.role] ?? '/login'} replace />} />
    </Routes>
  );
}

const router = createBrowserRouter([{ path: '*', element: <App /> }]);
createRoot(document.getElementById('root')).render(<RouterProvider router={router} />);
