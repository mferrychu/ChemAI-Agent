import React from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

function restoreTableRows(answer) {
  let fence;
  return answer.split('\n').map((line) => {
    const marker = /^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line);
    if (fence) {
      if (marker && marker[1][0] === fence[0] && marker[1].length >= fence.length && !marker[2].trim()) {
        fence = undefined;
      }
      return line;
    }
    if (marker) {
      fence = marker[1];
      return line;
    }
    const trimmed = line.trim();
    if (!trimmed.startsWith('|') || !trimmed.endsWith('|')) return line;

    // Recover adjacent rows only when the header and alignment row agree.
    const rows = trimmed.slice(1, -1).split(/(?<!\\)\|[ \t]+\|/);
    if (rows.length < 3) return line;
    const cells = (row) => row.split(/(?<!\\)\|/);
    const alignment = cells(rows[1]);
    if (alignment.length < 2 || !alignment.every((cell) => /^:?-+:?$/.test(cell.trim())) ||
        !rows.every((row) => cells(row).length === alignment.length)) return line;
    return rows.map((row) => `| ${row.trim()} |`).join('\n');
  }).join('\n');
}

const components = {
  table: ({ node, ...props }) => <div className="chat-table-scroll"><table {...props} /></div>,
};

export default function ChatAnswer({ answer }) {
  return <div className="chat-answer" aria-label="助教回答">
    <Markdown remarkPlugins={[remarkGfm]} disallowedElements={['img']} components={components}>
      {restoreTableRows(answer)}
    </Markdown>
  </div>;
}
