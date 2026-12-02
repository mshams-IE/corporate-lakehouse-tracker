import {Alert, Button, Group, List, Modal, Stack, Text, Textarea} from '@mantine/core';
import {useState, type ReactNode} from 'react';
import {ApiError} from '../api';
import {notifyError} from '../lib/hooks';
import {needsGateDialog} from '../lib/gate';

interface Pending {
  title: string;
  message: string;
  errors: string[];
  run: (reason?: string) => Promise<unknown>;
  onDone?: () => void;
}

export function useGateFlow(): {attempt: (opts: {title: string; run: (reason?: string) => Promise<unknown>; onDone?: () => void}) => Promise<void>; dialog: ReactNode} {
  const [pending, setPending] = useState<Pending | null>(null);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const attempt = async (opts: {title: string; run: (reason?: string) => Promise<unknown>; onDone?: () => void}) => {
    try {
      await opts.run(undefined);
      opts.onDone?.();
    } catch (e) {
      if (needsGateDialog(e)) {
        setReason('');
        setError('');
        setPending({title: opts.title, message: e.message, errors: e.gateErrors, run: opts.run, onDone: opts.onDone});
      } else notifyError(e, opts.title);
    }
  };

  const submit = async () => {
    if (!pending) return;
    setBusy(true);
    setError('');
    try {
      await pending.run(reason.trim());
      pending.onDone?.();
      setPending(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed');
    } finally {
      setBusy(false);
    }
  };

  const dialog = (
    <Modal opened={pending !== null} onClose={() => setPending(null)} title={pending?.title} size="lg">
      {pending && (
        <Stack>
          {pending.errors.length > 0 ? (
            <Alert color="yellow" title="This stage's gate is not met">
              <List size="sm">
                {pending.errors.map((e) => (
                  <List.Item key={e}>{e}</List.Item>
                ))}
              </List>
            </Alert>
          ) : (
            <Alert color="yellow">{pending.message}</Alert>
          )}
          <Text size="sm">Continue anyway by recording why. The reason is saved in the audit trail and the activity feed.</Text>
          <Textarea label="Reason" placeholder="For example: approved by the SteerCo on 12 Nov" value={reason} onChange={(e) => setReason(e.currentTarget.value)} minRows={3} autosize data-autofocus />
          {error && <Alert color="red">{error}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setPending(null)}>
              Cancel
            </Button>
            <Button color="orange" disabled={reason.trim().length < 3} loading={busy} onClick={submit}>
              Continue with reason
            </Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );

  return {attempt, dialog};
}
