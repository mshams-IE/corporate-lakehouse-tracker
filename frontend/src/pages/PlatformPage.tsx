import {ActionIcon, Anchor, Button, Group, Modal, NumberInput, Paper, Select, Stack, Text, TextInput, Title} from '@mantine/core';
import {IconArrowRight, IconPencil, IconPlus, IconTrash} from '@tabler/icons-react';
import {useQuery} from '@tanstack/react-query';
import {useMemo, useState} from 'react';
import {Link, useSearchParams} from 'react-router-dom';
import {get, put} from '../api';
import {CapabilityStrip, CONSUMERS, LakehouseDiagram} from '../components/Lakehouse';
import {HealthChip} from '../components/Revamp';
import {ErrorBox, Loading, PageHeader} from '../components/ui';
import {useAction, useCan, usePortfolio} from '../lib/hooks';
import type {CapabilityStatus, PlatformBlock, PlatformData, PortfolioRow} from '../types';

const STATUSES: CapabilityStatus[] = ['In place', 'Add', 'Upcoming'];

function CapabilityEditor({data, onClose}: {data: PlatformData; onClose: () => void}) {
  const [caps, setCaps] = useState(data.capabilities);
  const [more, setMore] = useState<number>(data.more_sources);
  const save = useAction(() => put('/api/settings/platform', {capabilities: caps.filter((c) => c.name.trim()), more_sources: more}), {ok: 'Platform updated', onDone: onClose});
  return (
    <Stack>
      {caps.map((c, i) => (
        <Group key={i} gap="xs" wrap="nowrap">
          <TextInput style={{flex: 1}} aria-label="Capability" value={c.name} maxLength={60} onChange={(e) => setCaps((l) => l.map((x, j) => (j === i ? {...x, name: e.currentTarget.value} : x)))} />
          <Select w={130} aria-label="Status" data={STATUSES} value={c.status} allowDeselect={false} onChange={(v) => setCaps((l) => l.map((x, j) => (j === i ? {...x, status: (v ?? 'Upcoming') as CapabilityStatus} : x)))} />
          <ActionIcon variant="subtle" color="gray" aria-label={`Remove ${c.name}`} onClick={() => setCaps((l) => l.filter((_, j) => j !== i))}>
            <IconTrash size={16} />
          </ActionIcon>
        </Group>
      ))}
      <Button variant="light" size="compact-sm" leftSection={<IconPlus size={14} />} disabled={caps.length >= 16} onClick={() => setCaps((l) => [...l, {name: '', status: 'Upcoming'}])} style={{alignSelf: 'flex-start'}}>
        Add capability
      </Button>
      <NumberInput label="Sources still to join" description="Shown under Sources as “+N more sources”" min={0} max={9999} value={more} onChange={(v) => setMore(Number(v) || 0)} />
      <Group justify="flex-end">
        <Button variant="default" onClick={onClose}>
          Cancel
        </Button>
        <Button loading={save.isPending} onClick={() => save.mutate(undefined)}>
          Save
        </Button>
      </Group>
    </Stack>
  );
}

function CaseList({ids, rows}: {ids: string[]; rows: Map<string, PortfolioRow>}) {
  if (!ids.length) return <Text c="dimmed" size="sm">No use case uses this yet.</Text>;
  return (
    <div className="lh-cases">
      {ids.map((id) => {
        const r = rows.get(id);
        if (!r) return null;
        return (
          <Link key={id} to={`/use-cases/${id}?tab=architecture`} className="lh-case">
            <span>
              <b>{r.name}</b>
              <small>{r.stage}</small>
            </span>
            <HealthChip row={r} />
          </Link>
        );
      })}
    </div>
  );
}

function BlockDetail({block, rows, onClear}: {block: PlatformBlock; rows: Map<string, PortfolioRow>; onClear: () => void}) {
  return (
    <Paper className="rv-card" p="lg">
      <Group justify="space-between" align="flex-start" mb="sm">
        <div>
          <Text className="rv-eyebrow">Platform block</Text>
          <Title order={3}>
            {block.label}
            {block.note && (
              <Text span c="dimmed" fw={500} size="md">
                {' '}
                · {block.note}
              </Text>
            )}
          </Title>
        </div>
        <Button variant="subtle" size="compact-sm" onClick={onClear}>
          Clear
        </Button>
      </Group>
      <div className="lh-detail">
        <Stack gap={6}>
          <Text fw={600} size="sm">
            {block.cases.length} use case{block.cases.length === 1 ? '' : 's'} rely on it
          </Text>
          <CaseList ids={block.cases} rows={rows} />
        </Stack>
        <Stack gap={6}>
          <Text fw={600} size="sm">
            Components named in their architectures
          </Text>
          {block.components.length ? (
            block.components.map((c) => (
              <Group key={c.name} justify="space-between" className="lh-comp">
                <Text size="sm">{c.name}</Text>
                <Text size="sm" c="dimmed">
                  {c.cases.length} use case{c.cases.length === 1 ? '' : 's'}
                </Text>
              </Group>
            ))
          ) : (
            <Text c="dimmed" size="sm">
              None yet.
            </Text>
          )}
        </Stack>
      </div>
    </Paper>
  );
}

function Coverage({data, rows, onTrace}: {data: PlatformData; rows: Map<string, PortfolioRow>; onTrace: (id: string) => void}) {
  const blocks = [...data.layers.flatMap((l) => l.blocks), data.governance].filter((b) => b.cases.length).sort((a, b) => b.cases.length - a.cases.length);
  const unmapped = data.cases.filter((c) => !c.blocks.length);
  return (
    <div className="lh-detail">
      <Paper className="rv-card" p="lg">
        <Text className="rv-eyebrow">Most relied on</Text>
        <Stack gap={8} mt="sm">
          {blocks.slice(0, 6).map((b) => (
            <div key={b.id} className="lh-bar">
              <span>{b.id === 'governance' ? 'Access control & governance' : b.label}</span>
              <i style={{width: `${(b.cases.length / Math.max(1, data.cases.length)) * 100}%`}} />
              <b>{b.cases.length}</b>
            </div>
          ))}
          {!blocks.length && (
            <Text c="dimmed" size="sm">
              Add components on a use case’s Architecture tab to see them here.
            </Text>
          )}
        </Stack>
      </Paper>
      <Paper className="rv-card" p="lg">
        <Text className="rv-eyebrow">Architecture coverage</Text>
        <Text mt="sm" size="sm">
          <b>{data.mapped}</b> of {data.cases.length} use cases have their architecture mapped to the platform.
        </Text>
        {unmapped.length > 0 && (
          <>
            <Text size="sm" c="dimmed" mt="sm" mb={4}>
              Not mapped yet:
            </Text>
            <CaseList ids={unmapped.map((c) => c.id)} rows={rows} />
          </>
        )}
        {data.mapped > 0 && (
          <Text size="sm" c="dimmed" mt="sm">
            Pick a use case in <b>Trace a use case</b> to light up its path.{' '}
            <Anchor component="button" size="sm" onClick={() => onTrace(data.cases.find((c) => c.blocks.length)!.id)}>
              Try one
            </Anchor>
          </Text>
        )}
      </Paper>
    </div>
  );
}

export function PlatformPage() {
  const can = useCan();
  const portfolio = usePortfolio();
  const platform = useQuery({queryKey: ['platform'], queryFn: () => get<PlatformData>('/api/platform')});
  const [params, setParams] = useSearchParams();
  const trace = params.get('trace');
  const [selected, setSelected] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const rows = useMemo(() => new Map((portfolio.data?.rows ?? []).map((r) => [r.id, r])), [portfolio.data]);

  if (platform.isLoading || portfolio.isLoading) return <Loading label="Drawing the platform" />;
  if (platform.error || !platform.data) return <ErrorBox error={platform.error} />;
  const data = platform.data;
  const block = selected ? [...data.layers.flatMap((l) => l.blocks), data.governance].find((b) => b.id === selected) : undefined;
  const traced = trace ? data.cases.find((c) => c.id === trace) : undefined;
  const setTrace = (id: string | null) => {
    setSelected(null);
    setParams(id ? {trace: id} : {}, {replace: true});
  };

  return (
    <Stack gap="md" className="rv-page">
      <PageHeader
        title="Corporate Data Lakehouse"
        subtitle="One governed platform for all data and use cases, opened to AI agents through MCP. Counts come from each use case’s architecture."
        actions={
          <>
            <Select
              aria-label="Trace a use case"
              placeholder="Trace a use case"
              w={260}
              clearable
              searchable
              data={data.cases.filter((c) => c.blocks.length).map((c) => ({value: c.id, label: c.name}))}
              value={trace}
              onChange={setTrace}
            />
            {can.manager && (
              <Button variant="default" leftSection={<IconPencil size={16} />} onClick={() => setEditing(true)}>
                Edit capabilities
              </Button>
            )}
          </>
        }
      />

      <Paper className="rv-card lh-card" p="lg">
        <Group justify="space-between" mb={8} wrap="wrap">
          <Text className="rv-eyebrow">Capabilities</Text>
          <div className="lh-legend">
            {STATUSES.map((s) => (
              <span key={s} data-status={s}>
                {s}
              </span>
            ))}
          </div>
        </Group>
        <CapabilityStrip capabilities={data.capabilities} />
        <div className="lh-powers" aria-hidden="true">
          <span>Powers</span>
        </div>
        {traced && (
          <Group className="lh-trace" justify="space-between" wrap="wrap">
            <Text size="sm">
              Showing the path of <b>{traced.name}</b> ({traced.stage}
              {traced.architecture_status ? `, architecture ${traced.architecture_status.toLowerCase()}` : ''}).
            </Text>
            <Group gap="xs">
              <Button component={Link} to={`/use-cases/${traced.id}?tab=architecture`} size="compact-sm" variant="light" rightSection={<IconArrowRight size={14} />}>
                Open its architecture
              </Button>
              <Button size="compact-sm" variant="subtle" onClick={() => setTrace(null)}>
                Show all
              </Button>
            </Group>
          </Group>
        )}
        <div className="lh-scroll">
          <LakehouseDiagram data={data} rows={rows} focus={trace} selected={selected} onSelect={(b) => setSelected((s) => (s === b.id ? null : b.id))} />
        </div>
        <div className="lh-consumers">
          <Text className="rv-eyebrow">Used every day by</Text>
          {CONSUMERS.map((c) => (
            <span key={c}>{c}</span>
          ))}
        </div>
      </Paper>

      {block ? <BlockDetail block={block} rows={rows} onClear={() => setSelected(null)} /> : <Coverage data={data} rows={rows} onTrace={setTrace} />}

      <Modal opened={editing} onClose={() => setEditing(false)} title="Platform capabilities" size="lg">
        {editing && <CapabilityEditor data={data} onClose={() => setEditing(false)} />}
      </Modal>
    </Stack>
  );
}
