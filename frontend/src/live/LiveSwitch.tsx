import {Group, Paper, Switch, Text, Title} from '@mantine/core';
import {put} from '../api';
import {useMutation, useQueryClient} from '@tanstack/react-query';
import {notifyError, notifyOk, useCan} from '../lib/hooks';
import {useLiveStatus, type LiveSwitchState} from './live';

const MODE: Record<string, string> = {demo: 'showing demo pipelines until a cluster is connected', live: 'collecting from your cluster', 'live+demo': 'collecting from your cluster, plus demo pipelines'};

/** Settings → General: a Manager switches live monitoring on or off for everyone, with no restart. */
export function LiveSwitch() {
  const can = useCan();
  const status = useLiveStatus();
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: (on: boolean) => put<LiveSwitchState>('/api/monitor/switch', {enabled: on}),
    onSuccess: (r) => {
      // Live views follow the switch on their own (they start or stop with it), so only the rest refetches.
      qc.setQueryData(['live-status'], r);
      void qc.invalidateQueries({predicate: (q) => !String(q.queryKey[0]).startsWith('live-')});
      notifyOk(r.enabled ? 'Live monitoring is on' : 'Live monitoring is off');
    },
    onError: (e) => notifyError(e),
  });
  const s = status.data;
  if (!s) return null;
  const on = save.isPending ? !!save.variables : s.enabled;
  return (
    <Paper withBorder p="md">
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <div>
          <Title order={5}>Live monitoring</Title>
          <Text size="sm" c="dimmed" mt={4} maw={620}>
            Adds live pipeline health from your Cloudera cluster: a Live now card on Today, live chips, a Live tab on each use case, live health on Platform, an alert bell and live answers in Monjez. When it is off, none of this appears.
          </Text>
          <Text size="xs" c="dimmed" mt={6}>
            {s.enabled ? `On, ${MODE[s.mode ?? ''] ?? 'running'}.` : 'Off.'}{' '}
            {s.source === 'env' ? `Following TRACKER_LIVE_MONITORING (${s.env_default ? 'on' : 'off'}) until a Manager changes it here.` : 'Set here by a Manager; this overrides TRACKER_LIVE_MONITORING.'}
          </Text>
        </div>
        <Switch size="md" checked={on} disabled={!can.manager || save.isPending} onChange={(e) => save.mutate(e.currentTarget.checked)} aria-label="Live monitoring" />
      </Group>
    </Paper>
  );
}
