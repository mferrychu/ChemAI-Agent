import React from 'react';

// Original line artwork from design-demos/C-question-bank.html.
const icons = {
  logo: <path d="M9 3h6M10 3v7l-5 8a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-8V3M8 15h8M11 18h1" />,
  panel: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M9 5v14" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  home: <><rect x="3" y="4" width="7" height="7" rx="1" /><rect x="14" y="4" width="7" height="7" rx="1" />
    <rect x="3" y="15" width="7" height="5" rx="1" /><rect x="14" y="15" width="7" height="5" rx="1" /></>,
  bank: <path d="M5 4h12a2 2 0 0 1 2 2v14H6a2 2 0 0 1-2-2V5a1 1 0 0 1 1-1zm2 12h12M8 8h7m-7 4h5" />,
  paper: <path d="M6 3h8l5 5v13H6zM14 3v6h5M9 13h7m-7 4h7" />,
  tag: <><path d="M3 5v7l8 8 9-9-8-8H5z" /><circle cx="8" cy="8" r="1" /></>,
  report: <path d="M4 4v16h16M9 15v-4m5 4V7m5 8V9" />,
  chat: <path d="M20 15a2 2 0 0 1-2 2H9l-5 3V6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2zM8 9h8m-8 4h5" />,
  star: <path d="m12 2 2.2 7.8L22 12l-7.8 2.2L12 22l-2.2-7.8L2 12l7.8-2.2z" />,
  arrow: <path d="M12 19V5m-5 5 5-5 5 5" />,
  right: <path d="m10 6 6 6-6 6" />,
  down: <path d="m6 9 6 6 6-6" />,
  trash: <path d="M4 7h16M10 7V4h4v3M6 7l1 13h10l1-13M10 10v7m4-7v7" />,
  menu: <path d="M4 6h16M4 12h16M4 18h16" />,
  more: <><circle cx="5" cy="12" r="1" /><circle cx="12" cy="12" r="1" /><circle cx="19" cy="12" r="1" /></>,
};

export default function WorkspaceIcon({ name }) {
  return <svg className="workspace-icon" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"
    fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round">
    {icons[name]}
  </svg>;
}
