import {Tooltip, UnstyledButton} from '@mantine/core';
import type {ReactNode} from 'react';
import {IconCheck, IconShieldLock} from '@tabler/icons-react';
import type {PlatformBlock, PlatformData, PortfolioRow} from '../types';
import {HEALTH_LABEL, HEALTH_VAR, healthClass} from './Revamp';

export const CONSUMERS = ['Leadership', 'Finance', 'Operations', 'Engineering', 'Analysts', 'Data scientists'];

const MEDALLION = [
  {n: 1, label: 'Bronze', note: 'Raw'},
  {n: 2, label: 'Silver', note: 'Cleansed'},
  {n: 3, label: 'Gold', note: 'Curated'},
];

export function CapabilityStrip({capabilities}: {capabilities: PlatformData['capabilities']}) {
  return (
    <div className="lh-caps" aria-label="Platform capabilities">
      {capabilities.map((c) => (
        <span key={c.name} className="lh-cap" data-status={c.status}>
          {c.status === 'In place' && <IconCheck size={13} stroke={3} />}
          {c.name}
          {c.status !== 'In place' && <small>{c.status}</small>}
        </span>
      ))}
    </div>
  );
}

function CaseDots({ids, rows}: {ids: string[]; rows: Map<string, PortfolioRow>}) {
  if (!ids.length) return null;
  const shown = ids.slice(0, 8);
  return (
    <span className="lh-dots" aria-hidden="true">
      {shown.map((id) => {
        const r = rows.get(id);
        const k = r ? healthClass(r) : 'hold';
        return <i key={id} style={{background: HEALTH_VAR[k]}} title={r ? `${r.name} · ${HEALTH_LABEL[k]}` : id} />;
      })}
      {ids.length > shown.length && <em>+{ids.length - shown.length}</em>}
    </span>
  );
}

/**
 * The Corporate Data Lakehouse drawn from live data. Each block shows how many use cases rely on it.
 * With `focus`, only that use case's blocks and the links between them are lit.
 */
export function LakehouseDiagram({
  data,
  rows,
  focus,
  selected,
  onSelect,
  compact,
}: {
  data: PlatformData;
  rows: Map<string, PortfolioRow>;
  focus?: string | null;
  selected?: string | null;
  onSelect?: (block: PlatformBlock) => void;
  compact?: boolean;
}) {
  const focusCase = focus ? data.cases.find((c) => c.id === focus) : undefined;
  const lit = new Set(focusCase?.blocks ?? []);
  const litLayers = data.layers.map((l) => l.blocks.some((b) => lit.has(b.id)));
  // A link is lit when the path passes through it, even across a layer the case skips (serving straight to dashboards).
  const linkLit = (i: number) => !focusCase || (litLayers.slice(0, i).some(Boolean) && litLayers.slice(i).some(Boolean));
  const state = (b: PlatformBlock) => (focusCase ? (lit.has(b.id) ? 'on' : 'off') : b.cases.length ? 'on' : 'idle');

  const Block = ({b, children}: {b: PlatformBlock; children?: ReactNode}) => {
    const n = b.cases.length;
    const label = `${b.label}${b.note ? `, ${b.note}` : ''}: ${n} use case${n === 1 ? '' : 's'}`;
    return (
      <UnstyledButton className="lh-block" data-state={state(b)} data-selected={selected === b.id || undefined} onClick={() => onSelect?.(b)} aria-label={label} aria-pressed={selected === b.id} disabled={!onSelect}>
        <span className="lh-block-top">
          <b>{b.label}</b>
          {!focusCase && <span className="lh-count">{n}</span>}
        </span>
        {b.note && <small>{b.note}</small>}
        {children}
        {!focusCase && !compact && <CaseDots ids={b.cases} rows={rows} />}
      </UnstyledButton>
    );
  };

  return (
    <div className="lh-wrap" data-focus={focusCase ? 'case' : undefined} data-compact={compact || undefined}>
      <div className="lh-foundation">
        {!compact && (
          <div className="lh-foundation-tag">
            <span>Foundation</span>
            <em>We are here</em>
          </div>
        )}
        <div className="lh-grid">
          {data.layers.map((layer, i) => (
            <div key={layer.id} className="lh-layer-wrap">
              {i > 0 && <span className="lh-link" data-lit={linkLit(i) || undefined} aria-hidden="true" />}
              <section className="lh-layer" data-layer={layer.id} aria-label={layer.label}>
                <header>
                  {layer.id === 'mcp' ? <span className="lh-mcp-title">{layer.label}</span> : layer.label}
                  {layer.note && <small>{layer.note}</small>}
                </header>
                {layer.blocks.map((b) => (
                  <Block key={b.id} b={b}>
                    {b.id === 'iceberg' && (
                      <span className="lh-medallion" aria-hidden="true">
                        {MEDALLION.map((m) => (
                          <span key={m.n} data-tier={m.label.toLowerCase()}>
                            <i>{m.n}</i>
                            {m.label}
                          </span>
                        ))}
                      </span>
                    )}
                  </Block>
                ))}
                {layer.id === 'sources' && !compact && !focusCase && data.more_sources > 0 && (
                  <Tooltip label="Joining the lakehouse in waves">
                    <span className="lh-more">
                      <b>+{data.more_sources}</b> more sources
                    </span>
                  </Tooltip>
                )}
              </section>
            </div>
          ))}
        </div>
        <UnstyledButton className="lh-governance" data-state={state(data.governance)} data-selected={selected === data.governance.id || undefined} onClick={() => onSelect?.(data.governance)} disabled={!onSelect} aria-label={`${data.governance.label}: ${data.governance.cases.length} use cases`}>
          <IconShieldLock size={16} />
          {data.governance.label}
          {!focusCase && <span className="lh-count">{data.governance.cases.length}</span>}
        </UnstyledButton>
      </div>
    </div>
  );
}
