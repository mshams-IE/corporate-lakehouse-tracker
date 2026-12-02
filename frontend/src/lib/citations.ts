export type CitationPart = {type: 'text'; text: string} | {type: 'link'; kind: string; id: string; raw: string};

const PATTERN = /\[\[([a-z_]+)\/([\w-]+)\]\]|\{([a-z_]+)\/([\w-]+)\}/g;

export function splitCitations(text: string): CitationPart[] {
  const parts: CitationPart[] = [];
  let last = 0;
  for (const match of text.matchAll(PATTERN)) {
    const index = match.index ?? 0;
    if (index > last) parts.push({type: 'text', text: text.slice(last, index)});
    const kind = match[1] || match[3];
    const id = match[2] || match[4];
    parts.push({type: 'link', kind, id, raw: match[0]});
    last = index + match[0].length;
  }
  if (last < text.length) parts.push({type: 'text', text: text.slice(last)});
  return parts;
}

export function sourceRoute(source: string): string | null {
  const [kind, id] = source.split('/');
  if (kind === 'use_cases' && id) return `/use-cases/${id}`;
  if (kind === 'use_cases') return '/portfolio';
  if (kind === 'dependencies') return '/portfolio';
  if (kind === 'effort') return '/team';
  return null;
}
