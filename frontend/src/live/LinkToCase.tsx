import {Button, Group, Modal, Select, Stack, Text} from '@mantine/core';
import {IconLink} from '@tabler/icons-react';
import {useState} from 'react';
import {get, put} from '../api';
import {useAction, useCan, usePortfolio} from '../lib/hooks';
import type {LiveCase} from './live';

const LINKABLE = new Set(['pipeline', 'nifi_flow', 'ssb_project', 'ssb_job', 'flink_job', 'kafka_topic', 'spark_app', 'yarn_app', 'oozie_workflow', 'airflow_dag', 'table']);

/** Link a pipeline or an asset to a use case: adds one link to that use case's live links (Contributors). */
export function LinkToCase({kind, pattern, what, size = 'sm'}: {kind: string; pattern: string; what: string; size?: 'xs' | 'sm'}) {
  const can = useCan();
  const portfolio = usePortfolio();
  const [open, setOpen] = useState(false);
  const [caseId, setCaseId] = useState<string | null>(null);
  const linkKind = LINKABLE.has(kind) ? kind : 'any';
  const save = useAction(
    async (id: string) => {
      const cur = await get<LiveCase>(`/api/monitor/use-cases/${id}`);
      if (cur.links.some((l) => l.kind === linkKind && l.pattern.toLowerCase() === pattern.toLowerCase())) return cur;
      return put<LiveCase>(`/api/monitor/use-cases/${id}/links`, {links: [...cur.links, {kind: linkKind, pattern}]});
    },
    {ok: 'Linked', onDone: () => setOpen(false)},
  );
  if (!can.contributor) return null;
  const cases = (portfolio.data?.rows ?? []).map((r) => ({value: r.id, label: r.name}));
  return (
    <>
      <Button size={size} variant="default" leftSection={<IconLink size={14} />} onClick={() => setOpen(true)}>
        Link to use case
      </Button>
      <Modal opened={open} onClose={() => setOpen(false)} title={`Link ${what} to a use case`}>
        <Stack>
          <Text size="sm" c="dimmed">
            The use case's Live tab, chip and alerts will follow "{pattern}" from now on. You can change its links on its Live tab.
          </Text>
          <Select label="Use case" placeholder="Pick a use case" searchable data={cases} value={caseId} onChange={setCaseId} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button disabled={!caseId} loading={save.isPending} onClick={() => caseId && save.mutate(caseId)}>
              Link
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}
