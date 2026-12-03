import {useEffect, useRef, useState} from 'react';
import {brandRuntime, rgbList} from '../theme/brand';
import type {PlatformBlock, PlatformData, PortfolioRow} from '../types';

/**
 * The Corporate Data Lakehouse page, exactly as designed (public/lakehouse/data-lakehouse.html),
 * shown in a frame. Live data is layered on top of its own elements without changing the file:
 * use-case counts, click to list the use cases behind a block, a lit path for one use case,
 * and the capability strip and "+N more sources" from the workspace settings.
 */
export const LAKEHOUSE_SRC = '/lakehouse/data-lakehouse.html';

/** Overlay styles in the active brand's colours. */
const overlayStyle = (brand: string, accent: string, brandRgb: string, accentRgb: string) => `
.ucb{position:absolute;top:-17px;right:-24px;margin:0;min-width:38px;height:38px;padding:0 10px;border-radius:19px;display:grid;place-items:center;
  background:${brand};color:#fff;font:800 21px/1 var(--head,system-ui);box-shadow:0 4px 12px rgba(${brandRgb},.35),0 0 0 3px #fff;z-index:9;pointer-events:none;
  animation:ucb-pop .35s cubic-bezier(.3,1.6,.5,1) both}
.gov2>.ucb,.j52b>.ucb{position:static;flex:none;margin-left:12px;box-shadow:none}
.gov2>.ucb{background:#fff;color:${brand}}
.ucb.zero{background:#9FB2C6;box-shadow:0 0 0 3px #fff}
@keyframes ucb-pop{from{transform:scale(0)}to{transform:scale(1)}}
.ucb-hit{cursor:pointer}
.ucb-hit:hover{outline:2px solid rgba(${brandRgb},.45);outline-offset:4px;border-radius:12px}
.ucb-sel{outline:3px solid ${accent}!important;outline-offset:5px;border-radius:12px}
html.ucb-trace .ucb-off{opacity:.16!important;filter:grayscale(1)!important;transition:opacity .4s,filter .4s}
html.ucb-trace .ucb-on{filter:drop-shadow(0 0 10px rgba(${accentRgb},.75)) drop-shadow(0 0 2px rgba(${accentRgb},.9))!important;transition:filter .4s}
html.ucb-case #ctrl,html.ucb-case #progress,html.ucb-case #notesPanel,html.ucb-case #overview,html.ucb-case #toast{display:none!important}
`;

const norm = (s: string | null | undefined) => (s ?? '').replace(/\s+/g, ' ').trim().toLowerCase();

/** The deck elements that stand for each platform block, found by their own labels. */
function blockElements(doc: Document): Record<string, HTMLElement[]> {
  const slide = doc.querySelector('.slide') ?? doc;
  const all = (sel: string) => [...slide.querySelectorAll<HTMLElement>(sel)];
  const labelled = (sel: string, label: string, inner = 'b,span,h4') =>
    all(sel).filter((el) => [...el.querySelectorAll(inner)].some((x) => norm(x.textContent) === label) || norm(el.textContent) === label);
  return {
    sap: labelled('.srci', 'sap'),
    crm: labelled('.srci', 'crm'),
    pi: labelled('.srci', 'pi'),
    estandard: all('.srci.srcd').length ? all('.srci.srcd') : labelled('.srci', 'estandard'),
    'other-sources': all('.j52b'),
    nifi: all('.fn2:not(.srv)'),
    streaming: labelled('.capi', 'stream processing'),
    iceberg: [...all('.medh2'), ...all('.medal')],
    spark: [...labelled('.dc2', 'data transformation'), ...labelled('.tool2', 'spark')],
    embeddings: [...labelled('.dc2', 'vector embeddings'), ...labelled('.tool2', 'indexing')],
    impala: [...labelled('.fn2.srv', 'sql access'), ...all('.dpill')],
    search: labelled('.fn2.srv', 'search'),
    'data-mcp': labelled('.mcpi', 'data mcp'),
    'catalog-mcp': labelled('.mcpi', 'catalog mcp'),
    'search-mcp': labelled('.mcpi', 'search mcp'),
    governance: [...all('.gov2'), ...all('.mcpi.key')],
    agents: labelled('.appi', 'ai agents'),
    dashboards: labelled('.appi', 'dashboards'),
    'business-apps': labelled('.appi', 'business apps'),
  };
}

const CAP_CLASS = {'In place': 'st-live', Add: 'st-new', Upcoming: 'st-next'} as const;
const CAP_MARK = {'In place': '✓', Add: 'Add', Upcoming: 'Upcoming'} as const;

/** Make the deck's capability strip and "+N" box match the workspace settings. */
function applySettings(doc: Document, data: PlatformData) {
  const list = doc.querySelector<HTMLElement>('.slide .capl');
  if (list && data.capabilities.length) {
    let cards = [...list.querySelectorAll<HTMLElement>(':scope > .capi')];
    while (cards.length < data.capabilities.length) {
      const c = cards[cards.length - 1].cloneNode(true) as HTMLElement;
      list.appendChild(c);
      cards = [...cards, c];
    }
    cards.slice(data.capabilities.length).forEach((c) => c.remove());
    data.capabilities.forEach((cap, i) => {
      const card = cards[i];
      card.classList.remove('st-live', 'st-new', 'st-next');
      card.classList.add(CAP_CLASS[cap.status]);
      const h = card.querySelector('h4');
      if (h && h.textContent !== cap.name) h.textContent = cap.name;
      const mark = card.querySelector('.stb');
      if (mark) mark.textContent = CAP_MARK[cap.status];
    });
  }
  const more = doc.querySelector('.slide .j52b b');
  if (more) more.textContent = `+${data.more_sources}`;
}

interface Props {
  data: PlatformData;
  rows: Map<string, PortfolioRow>;
  /** platform: counts and clickable blocks, with the deck's own controls. case: one use case's path only. */
  mode: 'platform' | 'case';
  focus?: string | null;
  selected?: string | null;
  onSelect?: (block: PlatformBlock) => void;
  title?: string;
}

export function LakehouseFrame({data, rows, mode, focus, selected, onSelect, title = 'Corporate Data Lakehouse'}: Props) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [doc, setDoc] = useState<Document | null>(null);
  const select = useRef(onSelect);
  const blocksById = useRef(new Map<string, PlatformBlock>());
  select.current = onSelect;

  // One-time wiring inside the frame: styles, clicks, and (for a use case) a single fixed slide.
  useEffect(() => {
    if (!doc) return;
    if (!doc.getElementById('ucb-style')) {
      const style = doc.createElement('style');
      style.id = 'ucb-style';
      style.textContent = overlayStyle(brandRuntime.primary, brandRuntime.accent, rgbList(brandRuntime.primary), rgbList(brandRuntime.accent));
      doc.head.appendChild(style);
    }
    const onClick = (e: MouseEvent) => {
      if (doc.documentElement.classList.contains('editing')) return;
      const hit = (e.target as Element | null)?.closest?.<HTMLElement>('[data-ucb]');
      const block = hit ? blocksById.current.get(hit.dataset.ucb!) : undefined;
      if (block && select.current) {
        e.stopPropagation();
        select.current(block);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      // A use case shows only the architecture slide: keep the deck's shortcuts from moving away.
      if (doc.documentElement.classList.contains('ucb-case') && !(e.ctrlKey || e.metaKey)) e.stopImmediatePropagation();
    };
    doc.addEventListener('click', onClick, true);
    doc.addEventListener('keydown', onKey, true);
    return () => {
      doc.removeEventListener('click', onClick, true);
      doc.removeEventListener('keydown', onKey, true);
    };
  }, [doc]);

  // Live data on top of the deck. Runs again whenever the data, the traced case or the selection changes.
  useEffect(() => {
    if (!doc) return;
    const root = doc.documentElement;
    root.classList.toggle('ucb-case', mode === 'case');
    root.classList.toggle('ucb-trace', !!focus);
    applySettings(doc, data);

    doc.querySelectorAll('.ucb').forEach((b) => b.remove());
    doc.querySelectorAll('[data-ucb]').forEach((el) => {
      el.classList.remove('ucb-hit', 'ucb-on', 'ucb-off', 'ucb-sel');
      el.removeAttribute('data-ucb');
      el.removeAttribute('title');
    });

    const focusCase = focus ? data.cases.find((c) => c.id === focus) : undefined;
    const lit = new Set(focusCase?.blocks ?? []);
    const blocks = [...data.layers.flatMap((l) => l.blocks), data.governance];
    blocksById.current = new Map(blocks.map((b) => [b.id, b]));
    const els = blockElements(doc);
    for (const b of blocks) {
      const targets = els[b.id] ?? [];
      targets.forEach((el, i) => {
        el.dataset.ucb = b.id;
        if (mode === 'platform') {
          el.classList.add('ucb-hit');
          const names = b.cases.map((id) => rows.get(id)?.name).filter(Boolean);
          el.title = names.length ? `${b.label}: ${names.join(', ')}` : `${b.label}: no use cases yet`;
        }
        // The capability strip is not part of a path, so it lights up but never dims.
        if (focusCase && (lit.has(b.id) || !el.closest('.b-cap'))) el.classList.add(lit.has(b.id) ? 'ucb-on' : 'ucb-off');
        if (selected === b.id) el.classList.add('ucb-sel');
        if (i === 0 && mode === 'platform' && !focusCase) {
          const badge = doc.createElement('mark');
          badge.className = b.cases.length ? 'ucb' : 'ucb zero';
          badge.textContent = String(b.cases.length);
          if (getComputedStyle(el).position === 'static') el.style.position = 'relative';
          el.appendChild(badge);
        }
      });
    }
  }, [doc, data, rows, mode, focus, selected]);

  return (
    <iframe
      ref={frame}
      className="lh-frame"
      src={`${LAKEHOUSE_SRC}#1`}
      title={title}
      onLoad={() => setDoc(frame.current?.contentDocument ?? null)}
    />
  );
}
