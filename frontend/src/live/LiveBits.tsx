import {Tooltip} from '@mantine/core';
import './live.css';
import {LIVE_LABEL, STATUS_LABEL, STATUS_VAR, useLiveSummary, type LiveStatus} from './live';

/** A status chip in the app's own chip style, with a pulsing dot. */
export function StatusChip({status, label, title}: {status: LiveStatus; label?: string; title?: string}) {
  const chip = (
    <span className="rv-chip lv-chip" data-status={status} style={{color: STATUS_VAR[status], background: `color-mix(in srgb, ${STATUS_VAR[status]} 14%, transparent)`}}>
      <i style={{background: STATUS_VAR[status]}} />
      {label ?? STATUS_LABEL[status]}
    </span>
  );
  return title ? <Tooltip label={title}>{chip}</Tooltip> : chip;
}

/** Live health of a use case's pipelines, next to its existing chips. Renders nothing when the add-on is off or the use case has no links. */
export function LiveChip({caseId}: {caseId: string}) {
  const summary = useLiveSummary();
  const row = summary.data?.cases.find((c) => c.id === caseId);
  if (!row) return null;
  return <StatusChip status={row.status} label={LIVE_LABEL[row.status]} title={row.headline} />;
}

/** Sparkline as plain SVG. */
export function LiveSpark({values, status, width = 120, height = 30}: {values: number[]; status: LiveStatus; width?: number; height?: number}) {
  if (values.length < 2) return <svg width={width} height={height} aria-hidden="true" />;
  const max = Math.max(...values);
  const min = Math.min(...values);
  const span = max - min || 1;
  const pts = values.map((v, i) => `${((i / (values.length - 1)) * width).toFixed(1)},${(height - 3 - ((v - min) / span) * (height - 8)).toFixed(1)}`);
  const color = STATUS_VAR[status];
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true" className="lv-spark">
      <path d={`M0,${height} L${pts.join(' L')} L${width},${height}Z`} fill={color} opacity={0.14} />
      <path d={`M${pts.join(' L')}`} fill="none" stroke={color} strokeWidth={2} />
    </svg>
  );
}
