import React from 'react';
import { Modal } from 'antd';
import './workspace-modules.css';

export function WorkspaceView({ title, description, footer, children }) {
  return <section className="workspace-module">
    <main className="workspace-module-scroll">
      <div className="workspace-module-inner">
        <header className="workspace-module-intro">
          <h1>{title}</h1>
          {description && <p>{description}</p>}
        </header>
        {children}
      </div>
    </main>
    <footer className="workspace-module-footer">{footer}</footer>
  </section>;
}

export function WorkspacePanel({ title, detail, children }) {
  return <section className="workspace-module-panel">
    <header><h2>{title}</h2>{detail && <small>{detail}</small>}</header>
    {children}
  </section>;
}

export function WorkspaceMetrics({ label, items }) {
  return <dl className="workspace-metrics" aria-label={label}>
    {items.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}
  </dl>;
}

export function WorkspaceDialog(props) {
  return <Modal centered width={500} closable={false} mask={{ closable: false }}
    className="question-bank-dialog workspace-dialog" {...props} />;
}

export function WorkspaceTable({ headings, rows }) {
  return <div className="workspace-module-table"><table>
    <thead><tr>{headings.map((heading) => <th scope="col" key={heading}>{heading}</th>)}</tr></thead>
    <tbody>{rows.map(([id, ...cells]) => <tr key={id}>
      {cells.map((cell, index) => <td key={headings[index]}>{cell}</td>)}
    </tr>)}</tbody>
  </table></div>;
}
