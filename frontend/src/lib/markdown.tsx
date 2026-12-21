import type { ReactNode } from 'react';

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const pattern = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\[[^\]]+\]\([^)]+\))/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let index = 0;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }
    const token = match[0];
    const key = `${keyPrefix}-${index++}`;
    if (token.startsWith('`')) {
      nodes.push(
        <code key={key} className="rounded bg-ink-800 px-1.5 py-0.5 font-mono text-[0.85em] text-tactical-soft">
          {token.slice(1, -1)}
        </code>,
      );
    } else if (token.startsWith('**')) {
      nodes.push(
        <strong key={key} className="font-semibold text-slate-100">
          {token.slice(2, -2)}
        </strong>,
      );
    } else {
      const linkMatch = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(token);
      if (linkMatch) {
        const href = linkMatch[2];
        const safe = /^(https?:\/\/|\/|#)/.test(href);
        nodes.push(
          safe ? (
            <a
              key={key}
              href={href}
              target={href.startsWith('http') ? '_blank' : undefined}
              rel="noreferrer noopener"
              className="text-tactical underline decoration-tactical/40 underline-offset-2 hover:decoration-tactical"
            >
              {linkMatch[1]}
            </a>
          ) : (
            <span key={key}>{linkMatch[1]}</span>
          ),
        );
      }
    }
    lastIndex = match.index + token.length;
  }
  if (lastIndex < text.length) nodes.push(text.slice(lastIndex));
  return nodes;
}

function splitRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((cell) => cell.trim());
}

export function Markdown({ source }: { source: string }): ReactNode {
  const lines = source.replace(/\r\n/g, '\n').split('\n');
  const blocks: ReactNode[] = [];
  let i = 0;
  let key = 0;

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i += 1;
      continue;
    }
    if (line.trim().startsWith('```')) {
      const code: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        code.push(lines[i]);
        i += 1;
      }
      i += 1;
      blocks.push(
        <pre
          key={key++}
          className="overflow-x-auto rounded-lg border border-ink-700 bg-ink-950 p-4 font-mono text-xs leading-relaxed text-slate-300"
        >
          <code>{code.join('\n')}</code>
        </pre>,
      );
      continue;
    }
    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    if (heading) {
      const level = heading[1].length;
      const content = renderInline(heading[2], `h${key}`);
      if (level === 1) {
        blocks.push(
          <h1 key={key++} className="text-2xl font-semibold tracking-tight text-slate-50">
            {content}
          </h1>,
        );
      } else if (level === 2) {
        blocks.push(
          <h2 key={key++} className="mt-8 border-b border-ink-700 pb-2 text-lg font-semibold text-slate-100">
            {content}
          </h2>,
        );
      } else if (level === 3) {
        blocks.push(
          <h3 key={key++} className="mt-6 text-base font-semibold text-ember-soft">
            {content}
          </h3>,
        );
      } else {
        blocks.push(
          <h4 key={key++} className="mt-4 text-sm font-semibold uppercase tracking-wide text-slate-300">
            {content}
          </h4>,
        );
      }
      i += 1;
      continue;
    }
    if (line.trim().startsWith('|') && i + 1 < lines.length && /^\s*\|?[\s:-]+\|/.test(lines[i + 1])) {
      const header = splitRow(line);
      const rows: string[][] = [];
      i += 2;
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        rows.push(splitRow(lines[i]));
        i += 1;
      }
      blocks.push(
        <div key={key++} className="overflow-x-auto rounded-lg border border-ink-700">
          <table className="w-full border-collapse text-left text-sm">
            <thead className="bg-ink-800/80">
              <tr>
                {header.map((cell, idx) => (
                  <th key={idx} className="border-b border-ink-700 px-3 py-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    {renderInline(cell, `th${idx}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rIdx) => (
                <tr key={rIdx} className="odd:bg-ink-850/40">
                  {row.map((cell, cIdx) => (
                    <td key={cIdx} className="border-b border-ink-800 px-3 py-2 align-top text-slate-300">
                      {renderInline(cell, `td${rIdx}-${cIdx}`)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }
    if (/^\s*([-*]|\d+\.)\s+/.test(line)) {
      const ordered = /^\s*\d+\.\s+/.test(line);
      const items: string[] = [];
      while (i < lines.length && /^\s*([-*]|\d+\.)\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*([-*]|\d+\.)\s+/, ''));
        i += 1;
      }
      const ListTag = ordered ? 'ol' : 'ul';
      blocks.push(
        <ListTag
          key={key++}
          className={`ml-5 space-y-1.5 text-sm leading-relaxed text-slate-300 ${ordered ? 'list-decimal' : 'list-disc'}`}
        >
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item, `li${idx}`)}</li>
          ))}
        </ListTag>,
      );
      continue;
    }
    if (line.trim().startsWith('>')) {
      const quote: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith('>')) {
        quote.push(lines[i].replace(/^\s*>\s?/, ''));
        i += 1;
      }
      blocks.push(
        <blockquote key={key++} className="rounded-r-lg border-l-2 border-tactical bg-tactical/5 px-4 py-3 text-sm text-slate-300">
          {renderInline(quote.join(' '), `bq${key}`)}
        </blockquote>,
      );
      continue;
    }
    if (/^\s*---+\s*$/.test(line)) {
      blocks.push(<hr key={key++} className="border-ink-700" />);
      i += 1;
      continue;
    }
    const paragraph: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^(#{1,4}\s|```|>\s?|\s*([-*]|\d+\.)\s+|\s*\|)/.test(lines[i])
    ) {
      paragraph.push(lines[i].trim());
      i += 1;
    }
    if (paragraph.length) {
      blocks.push(
        <p key={key++} className="text-sm leading-relaxed text-slate-300">
          {renderInline(paragraph.join(' '), `p${key}`)}
        </p>,
      );
    } else {
      i += 1;
    }
  }

  return <div className="space-y-4">{blocks}</div>;
}
