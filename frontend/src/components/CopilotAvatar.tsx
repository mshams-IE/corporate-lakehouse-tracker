import type {CopilotPhase} from '../lib/copilot';

const STATUS: Record<CopilotPhase, string> = {
  idle: 'READY',
  thinking: 'INFER',
  streaming: 'STREAM',
  error: 'FAULT',
};

/**
 * Monjez robot. Motion is driven by the phase class (see styles/monjez.css):
 * idle bobs and blinks, thinking scans its eyes, spins its ear gears and pulses the antenna,
 * streaming animates the mouth like a level meter. Reduced motion turns all of it off.
 */
export function CopilotAvatar({phase, size = 40}: {phase: CopilotPhase; size?: number}) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" className={`monjez-bot monjez-bot--${phase}`} role="img" aria-label={`Monjez ${STATUS[phase]}`}>
      <g className="mb-orbit">
        <circle cx="32" cy="4" r="2.2" />
        <circle cx="60" cy="32" r="1.8" />
        <circle cx="32" cy="60" r="1.6" />
      </g>
      <g className="mb-body">
        <g className="mb-ear">
          <circle cx="9" cy="34" r="5" />
          <path d="M9 29v10M4 34h10" />
        </g>
        <g className="mb-ear">
          <circle cx="55" cy="34" r="5" />
          <path d="M55 29v10M50 34h10" />
        </g>
        <line className="mb-antenna" x1="32" y1="14" x2="32" y2="7" />
        <circle className="mb-led" cx="32" cy="6" r="3" />
        <polygon className="mb-head" points="32,13 51,23 51,45 32,55 13,45 13,23" />
        <rect className="mb-visor" x="19" y="26" width="26" height="12" rx="4" />
        <g className="mb-eyes">
          <circle className="mb-eye" cx="27" cy="32" r="2.6" />
          <circle className="mb-eye" cx="37" cy="32" r="2.6" />
        </g>
        <g className="mb-mouth">
          <rect x="24" y="43" width="2.4" height="4" rx="1" />
          <rect x="28" y="43" width="2.4" height="4" rx="1" />
          <rect x="32" y="43" width="2.4" height="4" rx="1" />
          <rect x="36" y="43" width="2.4" height="4" rx="1" />
        </g>
      </g>
    </svg>
  );
}

export function CopilotStatusLine({phase}: {phase: CopilotPhase}) {
  const labels: Record<CopilotPhase, string> = {
    idle: 'Standing by',
    thinking: 'Reasoning…',
    streaming: 'Answering…',
    error: 'Connection issue',
  };
  return (
    <span className={`mono-status monjez-status monjez-status--${phase}`}>
      {STATUS[phase]} · {labels[phase]}
    </span>
  );
}
