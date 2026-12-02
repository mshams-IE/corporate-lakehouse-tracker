import {MantineProvider} from '@mantine/core';
import {render, screen, waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {describe, expect, it, vi} from 'vitest';
import {ApiError} from '../api';
import {useGateFlow} from './GateDialog';

function Harness({run, onDone}: {run: (reason?: string) => Promise<unknown>; onDone: () => void}) {
  const gate = useGateFlow();
  return (
    <>
      <button onClick={() => void gate.attempt({title: 'Move to Build', run, onDone})}>go</button>
      {gate.dialog}
    </>
  );
}

const renderHarness = (run: (reason?: string) => Promise<unknown>, onDone = vi.fn()) =>
  render(
    <MantineProvider>
      <Harness run={run} onDone={onDone} />
    </MantineProvider>,
  );

describe('gate dialog flow', () => {
  it('runs straight through when the gate is met', async () => {
    const run = vi.fn().mockResolvedValue({});
    const onDone = vi.fn();
    renderHarness(run, onDone);
    await userEvent.click(screen.getByText('go'));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(run).toHaveBeenCalledWith(undefined);
    expect(screen.queryByText('Continue with reason')).toBeNull();
  });

  it('asks for a reason when the gate fails and retries with it', async () => {
    const run = vi
      .fn()
      .mockRejectedValueOnce(new ApiError('Exit criteria not met', 409, ['Sponsor is required']))
      .mockResolvedValueOnce({});
    const onDone = vi.fn();
    renderHarness(run, onDone);
    await userEvent.click(screen.getByText('go'));
    expect(await screen.findByText('Sponsor is required')).toBeTruthy();
    const confirm = screen.getByRole('button', {name: 'Continue with reason'});
    expect((confirm as HTMLButtonElement).disabled).toBe(true);
    await userEvent.type(screen.getByLabelText('Reason'), 'Approved by SteerCo');
    await userEvent.click(confirm);
    await waitFor(() => expect(run).toHaveBeenLastCalledWith('Approved by SteerCo'));
    expect(onDone).toHaveBeenCalled();
  });
});
