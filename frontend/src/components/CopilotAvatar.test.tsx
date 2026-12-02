import {render, screen} from '@testing-library/react';
import {describe, expect, it} from 'vitest';
import type {CopilotPhase} from '../lib/copilot';
import {CopilotAvatar, CopilotStatusLine} from './CopilotAvatar';

const phases: CopilotPhase[] = ['idle', 'thinking', 'streaming', 'error'];

describe('CopilotAvatar', () => {
  it.each(phases)('renders phase %s with accessible label', (phase) => {
    render(<CopilotAvatar phase={phase} />);
    expect(screen.getByRole('img', {name: new RegExp(phase === 'idle' ? 'READY' : phase === 'thinking' ? 'INFER' : phase === 'streaming' ? 'STREAM' : 'FAULT')}))
      .toBeTruthy();
  });
});

describe('CopilotStatusLine', () => {
  it.each(phases)('shows status for %s', (phase) => {
    const {container} = render(<CopilotStatusLine phase={phase} />);
    expect(container.querySelector('.mono-status')?.textContent).toMatch(/\S+/);
  });
});