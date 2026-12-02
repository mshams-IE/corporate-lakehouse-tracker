import {Tooltip, UnstyledButton} from '@mantine/core';
import type {ReactNode} from 'react';
import {Link} from 'react-router-dom';
import type {PortfolioRow} from '../types';

/** One health class per use case, so every count on screen means the same thing. */
export type HealthClass = 'ok' | 'review' | 'risk' | 'blocked' | 'hold';

export function healthClass(r: Pick<PortfolioRow, 'state' | 'health' | 'health_suggested'>): HealthClass {
  if (r.state !== 'Active') return 'hold';
  if (r.health === 'Blocked') return 'blocked';
  if (r.health === 'At risk') return 'risk';
  if (r.health_suggested !== 'On track') return 'review';
  return 'ok';
}

export const HEALTH_LABEL: Record<HealthClass, string> = {
  ok: 'On track',
  review: 'Review suggested',
  risk: 'At risk',
  blocked: 'Blocked',
  hold: 'On hold',
};

export const HEALTH_VAR: Record<HealthClass, string> = {
  ok: 'var(--rv-ok)',
  review: 'var(--rv-review)',
  risk: 'var(--rv-risk)',
  blocked: 'var(--rv-blocked)',
  hold: 'var(--rv-hold)',
};

export function healthCounts(rows: PortfolioRow[]) {
  const counts: Record<HealthClass, number> = {ok: 0, review: 0, risk: 0, blocked: 0, hold: 0};
  rows.filter((r) => r.state === 'Active').forEach((r) => counts[healthClass(r)]++);
  return counts;
}

export function initials(name: string | null | undefined): string {
  if (!name) return '?';
  return name
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => w[0])
    .slice(0, 2)
    .join('')
    .toUpperCase();
}

const AVATAR_COLORS = ['#087563', '#007aa1', '#7a5af5', '#c2410c', '#0f766e', '#b45309'];

export function avatarColor(name: string | null | undefined): string {
  if (!name) return 'var(--rv-hold)';
  let h = 0;
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return AVATAR_COLORS[h % AVATAR_COLORS.length];
}

export function PersonAvatar({name, size = 32}: {name: string | null | undefined; size?: number}) {
  return (
    <span className="rv-avatar" style={{width: size, height: size, fontSize: Math.round(size * 0.38), background: avatarColor(name)}} title={name || 'Not assigned'}>
      {initials(name)}
    </span>
  );
}

/** Segmented donut. Values are counts; zero segments are skipped. */
export function Ring({size, stroke, parts, track, children, label}: {size: number; stroke: number; parts: {value: number; color: string}[]; track: string; children?: ReactNode; label: string}) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const total = parts.reduce((a, p) => a + p.value, 0) || 1;
  const visible = parts.filter((p) => p.value > 0);
  const gap = visible.length > 1 ? 3 : 0;
  let offset = 0;
  return (
    <div className="rv-ring" style={{width: size, height: size}} role="img" aria-label={label}>
      <svg viewBox={`0 0 ${size} ${size}`} width={size} height={size} style={{transform: 'rotate(-90deg)'}}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={track} strokeWidth={stroke} />
        {visible.map((p, i) => {
          const len = (c * p.value) / total;
          const el = <circle key={i} className="rv-ring-seg" cx={size / 2} cy={size / 2} r={r} fill="none" stroke={p.color} strokeWidth={stroke} strokeDasharray={`${Math.max(len - gap, 0)} ${c}`} strokeDashoffset={-offset} />;
          offset += len;
          return el;
        })}
      </svg>
      <div className="rv-ring-center">{children}</div>
    </div>
  );
}

/** Chevron stage flow with a dot per use case, coloured by health. */
export function StageFlow({stages, rows, tall, names}: {stages: string[]; rows: PortfolioRow[]; tall?: boolean; names?: boolean}) {
  return (
    <div className="rv-flow" style={{gridTemplateColumns: `repeat(${stages.length}, minmax(${names ? 110 : 92}px, 1fr))`}}>
      {stages.map((stage) => {
        const inStage = rows.filter((r) => r.stage === stage && r.state !== 'Rejected');
        return (
          <div key={stage} className="rv-stage" data-live={stage === 'Live' || undefined} style={tall ? {minHeight: 160} : undefined}>
            <span className="rv-stage-name">{stage}</span>
            <span className="rv-stage-count">{inStage.length}</span>
            {names ? (
              <div className="rv-stage-names">
                {inStage.map((r) => (
                  <span key={r.id}>
                    <i style={{background: HEALTH_VAR[healthClass(r)]}} />
                    {r.name}
                  </span>
                ))}
              </div>
            ) : (
              <div className="rv-dots">
                {inStage.map((r) => (
                  <Tooltip key={r.id} label={`${r.name} · ${HEALTH_LABEL[healthClass(r)]}`}>
                    <UnstyledButton component={Link} to={`/use-cases/${r.id}`} className="rv-dot" style={{background: HEALTH_VAR[healthClass(r)]}} aria-label={`${r.name}, ${HEALTH_LABEL[healthClass(r)]}`}>
                      {initials(r.name)}
                    </UnstyledButton>
                  </Tooltip>
                ))}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function HealthLegend({classes = ['ok', 'review', 'risk', 'blocked', 'hold']}: {classes?: HealthClass[]}) {
  return (
    <div className="rv-legend-inline">
      {classes.map((k) => (
        <span key={k}>
          <i style={{background: HEALTH_VAR[k]}} />
          {HEALTH_LABEL[k]}
        </span>
      ))}
    </div>
  );
}

export function HealthChip({row}: {row: Pick<PortfolioRow, 'state' | 'health' | 'health_suggested'>}) {
  const k = healthClass(row);
  return (
    <span className="rv-chip" style={{color: HEALTH_VAR[k], background: `color-mix(in srgb, ${HEALTH_VAR[k]} 14%, transparent)`}}>
      <i style={{background: HEALTH_VAR[k]}} />
      {HEALTH_LABEL[k]}
    </span>
  );
}

/** Sparkline as plain SVG: area fill and an emphasised last point. */
export function Spark({values, color}: {values: number[]; color: string}) {
  if (values.length < 2) return null;
  const w = 160;
  const h = 34;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  const pts = values.map((v, i) => [(i * w) / (values.length - 1), h - 4 - ((v - min) / range) * (h - 10)]);
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(' ');
  const last = pts[pts.length - 1];
  return (
    <svg className="rv-spark" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" aria-hidden="true">
      <path d={`${line} L${w} ${h} L0 ${h}Z`} fill={color} opacity={0.12} />
      <path d={line} fill="none" stroke={color} strokeWidth={2} vectorEffect="non-scaling-stroke" />
      <circle cx={last[0] - 2} cy={last[1]} r={2.6} fill={color} />
    </svg>
  );
}
