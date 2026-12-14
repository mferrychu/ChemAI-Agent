import React, { useEffect, useRef, useState } from 'react';
import './teacher-workspace.css';

export const workspaceTheme = {
  token: {
    colorPrimary: '#f54e00', colorPrimaryHover: '#e74800', colorPrimaryActive: '#d04200',
    colorPrimaryBg: '#f7f7f4', colorPrimaryBgHover: '#eeede7',
    colorPrimaryBorder: '#c2beb1', colorLink: '#4e4a3d', colorLinkHover: '#26251e',
    colorText: '#26251e', colorTextSecondary: '#5a5852', colorTextLightSolid: '#fff',
    colorInfo: '#5a5852', colorInfoBg: '#f7f7f4', colorInfoBorder: '#cfcdc4',
    colorError: '#cf2d56',
    colorBorder: '#cfcdc4', colorBorderSecondary: '#e6e5e0', colorBgBase: '#fff',
    colorBgLayout: '#f7f7f4', colorBgContainer: '#fff', colorBgElevated: '#fff',
    colorFillSecondary: '#eeede7', colorFillTertiary: '#f7f7f4', colorTextDisabled: '#8c897b',
    controlOutline: 'rgba(245,78,0,0.22)', controlHeight: 40, fontSize: 16, borderRadius: 8,
    wireframe: true, boxShadow: 'none', boxShadowSecondary: 'none', boxShadowTertiary: 'none',
    fontFamily: 'Inter, "Microsoft YaHei UI", "PingFang SC", system-ui, sans-serif',
  },
  components: {
    Select: {
      optionSelectedBg: '#eeede7', optionActiveBg: '#f7f7f4',
      optionSelectedColor: '#26251e', activeBorderColor: '#f54e00', hoverBorderColor: '#807d72',
      controlHeight: 44,
    },
    Input: { controlHeight: 44 },
    Button: { primaryShadow: 'none', primaryColor: '#fff' },
    Modal: { contentBg: '#fff', headerBg: '#fff' },
    Drawer: { colorBgElevated: '#fff' },
    Table: { headerBg: '#f7f7f4', rowHoverBg: '#fafaf7' },
  },
};

export function localValue(key, fallback) {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
}

export function remember(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* optional preference */ }
}

export function usePaneSizes(key) {
  const [widths, setWidths] = useState(() => localValue(key, [229, 422]));
  const [viewport, setViewport] = useState(() => window.innerWidth);
  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => {
    const resize = () => setViewport(window.innerWidth);
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, []);
  useEffect(() => remember(key, widths), [key, widths]);
  const leftMax = Math.min(340, Math.max(185, viewport - 680));
  const left = collapsed ? 66 : Math.min(leftMax, widths[0]);
  const middleMax = Math.max(315, viewport - left - 364);
  const middle = Math.min(middleMax, widths[1]);
  function resize(index, value) {
    setWidths((previous) => previous.map((size, i) => index === i
      ? Math.max(i === 0 ? 185 : 315, Math.min(value, i === 0 ? leftMax : middleMax)) : size));
  }
  return { left, middle, collapsed, setCollapsed, resize };
}

export function Separator({ width, minimum, label, onResize, disabled = false }) {
  const drag = useRef(null);
  return <div className="workspace-separator" role="separator" aria-orientation="vertical"
    aria-label={label} aria-valuemin={minimum} aria-valuenow={width} aria-disabled={disabled} tabIndex={disabled ? -1 : 0}
    onPointerDown={(event) => {
      if (disabled || event.button !== 0) return;
      drag.current = { x: event.clientX, width };
      event.currentTarget.setPointerCapture(event.pointerId);
    }}
    onPointerMove={(event) => {
      if (drag.current) onResize(drag.current.width + event.clientX - drag.current.x);
    }}
    onLostPointerCapture={() => { drag.current = null; }}
    onKeyDown={(event) => {
      if (disabled || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
      event.preventDefault();
      onResize(width + (event.key === 'ArrowLeft' ? -16 : 16));
    }}><span /></div>;
}
