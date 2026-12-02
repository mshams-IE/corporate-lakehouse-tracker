import {Alert, Badge, Button, Group, Menu, Modal, Paper, Stack, Text, Textarea, TextInput} from '@mantine/core';
import {IconClock, IconDots} from '@tabler/icons-react';
import {useQueryClient} from '@tanstack/react-query';
import {useState} from 'react';
import {useNavigate} from 'react-router-dom';
import {patch, post} from '../api';
import {useCopilot} from '../lib/copilot';
import {severityColor} from '../lib/format';
import {notifyError, useAction, useCan, usePortfolio} from '../lib/hooks';
import type {Alert as AlertT} from '../types';
import {useGateFlow} from './GateDialog';
import {PersonSelect} from './ui';

type Kind = 'owner' | 'date' | 'update' | 'nudge' | 'depowner' | null;

export function AlertCard({alert}: {alert: AlertT}) {
  const navigate = useNavigate();
  const copilot = useCopilot();
  const can = useCan();
  const portfolio = usePortfolio();
  const {attempt, dialog} = useGateFlow();
  const qc = useQueryClient();
  const [kind, setKind] = useState<Kind>(null);
  const [value, setValue] = useState('');
  const [nudge, setNudge] = useState<{message: string; mode: string} | null>(null);
  const fix = alert.fix;
  const row = portfolio.data?.rows.find((r) => r.id === (fix.use_case_id ?? alert.use_case_id));

  const snooze = useAction((p: {days: number; dismiss?: boolean}) => post('/api/alerts/snooze', {key: alert.key, ...p}), {ok: 'Alert hidden'});
  const save = useAction(
    async () => {
      if (kind === 'owner' && row) return patch(`/api/use-cases/${row.id}`, {version: row.version, fields: {owner_id: value}});
      if (kind === 'date' && row) return patch(`/api/use-cases/${row.id}`, {version: row.version, fields: {target_date: value}});
      if (kind === 'update' && row) return post('/api/change-sets/apply', {description: `Status update: ${row.name}`, ops: [{op: 'log_note', use_case_id: row.id, text: value}]});
      if (kind === 'depowner' && fix.dependency_id) return patch(`/api/dependencies/${fix.dependency_id}`, {fields: {owner_id: value}});
      return null;
    },
    {ok: 'Fixed', onDone: () => setKind(null)},
  );
  const draftNudge = useAction(() => post<{message: string; mode: string}>('/api/today/nudge', {owner_id: fix.owner_id ?? null}), {silent: true, onDone: (r) => {
    setNudge(r);
    setKind('nudge');
  }});

  const open = (k: Kind) => {
    setValue('');
    setKind(k);
  };

  let primary: {label: string; run: () => void; disabled?: boolean} | null = null;
  switch (fix.type) {
    case 'advance':
      primary = {
        label: `Advance to ${fix.to}`,
        disabled: !can.manager,
        run: () => void attempt({title: `Advance ${alert.use_case_name}`, run: (reason) => post(`/api/use-cases/${alert.use_case_id}/advance`, {override_reason: reason}).then(() => undefined), onDone: () => void qc.invalidateQueries()}),
      };
      break;
    case 'set_owner':
      primary = {label: 'Assign lead', disabled: !can.contributor, run: () => open('owner')};
      break;
    case 'set_date':
      primary = {label: 'Set date', disabled: !can.contributor, run: () => open('date')};
      break;
    case 'log_update':
      primary = {label: 'Log update', disabled: !can.contributor, run: () => open('update')};
      break;
    case 'assign_dep_owner':
      primary = {label: 'Assign owner', disabled: !can.contributor, run: () => open('depowner')};
      break;
    case 'nudge':
      primary = {label: 'Draft reminder', run: () => draftNudge.mutate(undefined)};
      break;
    case 'review':
      primary = {label: 'Review updates', run: () => copilot.open('notes', fix.meeting_id ?? null)};
      break;
    default:
      primary = {label: 'Open', run: () => navigate(fix.route ?? (alert.use_case_id ? `/use-cases/${alert.use_case_id}` : '/portfolio'))};
  }

  const needsPeople = kind === 'owner' || kind === 'depowner';
  return (
    <Paper withBorder p="sm" radius="md">
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <Stack gap={2} style={{minWidth: 0}}>
          <Group gap="xs">
            <Badge color={severityColor[alert.severity]} size="sm" variant="light">
              {alert.severity}
            </Badge>
            <Text fw={600} size="sm" style={{cursor: alert.use_case_id ? 'pointer' : 'default'}} onClick={() => alert.use_case_id && navigate(`/use-cases/${alert.use_case_id}`)}>
              {alert.title}
            </Text>
          </Group>
          {alert.detail && (
            <Text size="xs" c="dimmed" lineClamp={2}>
              {alert.detail}
            </Text>
          )}
        </Stack>
        <Group gap={4} wrap="nowrap">
          {primary && (
            <Button size="compact-sm" variant="light" disabled={primary.disabled} onClick={primary.run} loading={draftNudge.isPending}>
              {primary.label}
            </Button>
          )}
          <Menu position="bottom-end">
            <Menu.Target>
              <Button size="compact-sm" variant="subtle" color="gray" px={6} aria-label="More">
                <IconDots size={16} />
              </Button>
            </Menu.Target>
            <Menu.Dropdown>
              {alert.use_case_id && <Menu.Item onClick={() => navigate(`/use-cases/${alert.use_case_id}`)}>Open use case</Menu.Item>}
              <Menu.Item leftSection={<IconClock size={14} />} disabled={!can.contributor} onClick={() => snooze.mutate({days: 3})}>
                Snooze 3 days
              </Menu.Item>
              <Menu.Item leftSection={<IconClock size={14} />} disabled={!can.contributor} onClick={() => snooze.mutate({days: 14})}>
                Snooze 2 weeks
              </Menu.Item>
              <Menu.Item color="red" disabled={!can.contributor} onClick={() => snooze.mutate({days: 365, dismiss: true})}>
                Dismiss
              </Menu.Item>
            </Menu.Dropdown>
          </Menu>
        </Group>
      </Group>
      {dialog}
      <Modal opened={kind !== null && kind !== 'nudge'} onClose={() => setKind(null)} title={alert.title}>
        <Stack>
          {needsPeople && <PersonSelect people={portfolio.data?.people ?? []} label="Choose a person" value={value || null} onChange={(v) => setValue(v ?? '')} />}
          {kind === 'date' && <TextInput type="date" label="Target date" value={value} onChange={(e) => setValue(e.currentTarget.value)} />}
          {kind === 'update' && <Textarea label="Status update" minRows={3} autosize value={value} onChange={(e) => setValue(e.currentTarget.value)} placeholder="What changed since the last update?" />}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setKind(null)}>
              Cancel
            </Button>
            <Button disabled={!value.trim()} loading={save.isPending} onClick={() => save.mutate(undefined, {onError: (e) => notifyError(e)})}>
              Save
            </Button>
          </Group>
        </Stack>
      </Modal>
      <Modal opened={kind === 'nudge'} onClose={() => setKind(null)} title="Draft reminder" size="lg">
        {nudge && (
          <Stack>
            <Textarea value={nudge.message} onChange={(e) => setNudge({...nudge, message: e.currentTarget.value})} autosize minRows={4} />
            <Alert color="gray">Nothing is sent from here. Copy the text into your chat or email.</Alert>
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setKind(null)}>
                Close
              </Button>
              <Button onClick={() => void navigator.clipboard?.writeText(nudge.message)}>Copy</Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </Paper>
  );
}
