import type {CSSProperties} from 'react';
import type {CopilotPhase} from '../lib/copilot';
import {clouderaOrange, lakehouse} from '../theme/tokens';

const LED: Record<CopilotPhase, string> = {
  idle: lakehouse[6],
  thinking: clouderaOrange,
  streaming: clouderaOrange,
  error: '#e03131',
};

const STATUS: Record<CopilotPhase, string> = {
  idle: 'READY',
  thinking: 'INFER',
  streaming: 'STREAM',
  error: 'FAULT',
};

export function CopilotAvatar({phase, size = 40}: {phase: CopilotPhase; size?: number}) {
  const led = LED[phase];
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 48 48"
      className={`copilot-avatar copilot-avatar--${phase}`}
      style={{'--copilot-led': led} as CSSProperties}
      role="img"
      aria-label={`Monjez ${STATUS[phase]}`}
    >
      <polygon className="copilot-frame" points="24,4 42,14 42,34 24,44 6,34 6,14" fill="var(--cc-surface-elevated)" stroke={lakehouse[6]} strokeWidth="2" />
      <line className="copilot-antenna" x1="24" y1="4" x2="24" y2="0" stroke={clouderaOrange} strokeWidth="2" strokeLinecap="round" />
      <circle cx="24" cy="0" r="2" fill={led} />
      <rect className="copilot-eye" x="16" y="20" width="16" height="8" rx="2" fill="#0b1419" stroke={led} strokeWidth="1.5" />
      <circle cx="24" cy="24" r="2.5" fill={led} />
      <rect x="14" y="32" width="20" height="4" rx="1" fill={lakehouse[4]} opacity="0.6" />
    </svg>
  );
}

export function CopilotStatusLine({phase}: {phase: CopilotPhase}) {
  const labels: Record<CopilotPhase, string> = {
    idle: 'Standing by',
    thinking: 'Retrieving portfolio…',
    streaming: 'Composing answer…',
    error: 'Connection issue',
  };
  return (
    <span className="mono-status" style={{color: LED[phase]}}>
      {STATUS[phase]} · {labels[phase]}
    </span>
  );
}