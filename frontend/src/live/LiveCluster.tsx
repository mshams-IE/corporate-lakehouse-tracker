import {Anchor, Badge, Button, Group, Pagination, Paper, SegmentedControl, Select, SimpleGrid, Stack, Table, Tabs, Text, TextInput, Title, UnstyledButton} from '@mantine/core';
import {IconArrowLeft, IconMessageCircle, IconSearch} from '@tabler/icons-react';
import {useState} from 'react';
import {Link, useNavigate, useSearchParams} from 'react-router-dom';
import {ErrorBox, Loading, PageHeader} from '../components/ui';
import {useCopilot} from '../lib/copilot';
import {AssetDrawer, SevDot} from './AssetDrawer';
import {KIND_LABEL, MODE_LABEL, useClusterQuery, type ClusterEvent, type JobRow, type Overview, type Paged, type PipelineRow, type PipelineView} from './cluster';
import {LinkToCase} from './LinkToCase';
import {LiveSpark, StatusChip} from './LiveBits';
import {LiveSources} from './LiveSources';
import {LiveBody} from './LiveTab';
import {agoSec, fmtNum, STATUS_VAR, type LiveStatus} from './live';

const STATUS_FILTER = [
  {value: '', label: 'All'},
  {value: 'fail', label: 'Failing'},
  {value: 'warn', label: 'Degraded'},
  {value: 'ok', label: 'Healthy'},
  {value: 'idle', label: 'Idle'},
];

function useAssetParam() {
  const [params, setParams] = useSearchParams();
  const asset = params.get('asset');
  const set = (id: string | null) => {
    const next = new URLSearchParams(params);
    if (id) next.set('asset', id);
    else next.delete('asset');
    setParams(next);
  };
  return [asset, set] as const;
}

function rate(v: number) {
  return v >= 1 ? `${fmtNum(v)}/s` : v > 0 ? `${fmtNum(v * 3600)}/h` : '0/s';
}

function Area({points, height = 120}: {points: [number, number][]; height?: number}) {
  if (points.length < 2)
    return (
      <Text size="sm" c="dimmed">
        Building history. The chart fills in as the monitor runs.
      </Text>
    );
  const W = 1000;
  const max = Math.max(...points.map((p) => p[1])) || 1;
  const t0 = points[0][0];
  const span = points[points.length - 1][0] - t0 || 1;
  const xy = points.map(([t, v]) => `${(((t - t0) / span) * W).toFixed(1)},${(height - 4 - (v / max) * (height - 14)).toFixed(1)}`);
  return (
    <svg viewBox={`0 0 ${W} ${height}`} preserveAspectRatio="none" width="100%" height={height} aria-label="Throughput, last 3 hours">
      <path d={`M0,${height} L${xy.join(' L')} L${W},${height}Z`} fill="var(--brand-primary)" opacity={0.12} />
      <path d={`M${xy.join(' L')}`} fill="none" stroke="var(--brand-primary)" strokeWidth={2} vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

function Stat({label, value, tone}: {label: string; value: string | number; tone?: LiveStatus}) {
  return (
    <Paper className="rv-card lv-kpi" p="md">
      <Text className="rv-eyebrow">{label}</Text>
      <b style={{color: tone && tone !== 'ok' ? STATUS_VAR[tone] : undefined}}>{value}</b>
    </Paper>
  );
}

function EventRow({e}: {e: ClusterEvent}) {
  return (
    <div className="lv-ev">
      <SevDot severity={e.severity} />
      <span>
        {e.message}
        {e.pipeline && e.pipeline_id && (
          <>
            {' · '}
            <Anchor component={Link} to={`/live/pipeline?id=${encodeURIComponent(e.pipeline_id)}`} size="sm">
              {e.pipeline}
            </Anchor>
          </>
        )}
      </span>
      <Text span size="xs" c="dimmed" style={{whiteSpace: 'nowrap'}}>
        {agoSec(e.ts)}
      </Text>
    </div>
  );
}

function PipelineCard({p}: {p: PipelineRow}) {
  return (
    <UnstyledButton component={Link} to={`/live/pipeline?id=${encodeURIComponent(p.id)}`} className="rv-card lv-pcard">
      <Group justify="space-between" wrap="nowrap" gap="xs">
        <Text fw={700} lineClamp={1} title={p.name}>
          {p.name}
        </Text>
        <StatusChip status={p.status} />
      </Group>
      <Text size="xs" c="dimmed" mt={2} lineClamp={1}>
        {p.n_assets} parts · {Object.entries(p.kinds)
          .map(([k, n]) => `${n} ${KIND_LABEL[k] ?? k}`)
          .join(', ')}
      </Text>
      <Group justify="space-between" align="flex-end" mt={8} wrap="nowrap">
        <div>
          <Text size="sm" fw={600}>
            {rate(p.throughput || 0)}
          </Text>
          <Text size="xs" c="dimmed">
            {p.lag ? `lag ${fmtNum(p.lag)}` : p.owner ? p.owner : p.source === 'demo' ? 'demo' : ''}
          </Text>
        </div>
        <LiveSpark values={p.spark} status={p.status} width={110} height={30} />
      </Group>
    </UnstyledButton>
  );
}

function OverviewTab({onAsset, onTab}: {onAsset: (id: string) => void; onTab: (tab: string, extra?: Record<string, string>) => void}) {
  const q = useClusterQuery<Overview>('overview', '/api/monitor/overview');
  const attention = useClusterQuery<Paged<PipelineRow>>('attention', '/api/monitor/pipelines', {status: 'fail,warn', size: 6});
  if (q.isLoading) return <Loading label="Reading the cluster" />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const o = q.data;
  return (
    <Stack gap="md">
      <div className="lv-kpis">
        <Stat label="Pipelines" value={o.pipelines.total} />
        <Stat label="Failing" value={o.pipelines.fail} tone={o.pipelines.fail ? 'fail' : 'ok'} />
        <Stat label="Degraded" value={o.pipelines.warn} tone={o.pipelines.warn ? 'warn' : 'ok'} />
        <Stat label="Data in" value={rate(o.throughput)} />
        <Stat label="Max topic lag" value={fmtNum(o.max_lag)} />
      </div>
      <Paper className="rv-card" p="md">
        <Title order={4} mb={8}>
          Services
        </Title>
        {o.services.length ? (
          <SimpleGrid cols={{base: 1, sm: 2, lg: 3}} spacing="xs">
            {o.services.map((s) => (
              <div key={s.id} className="lv-svc">
                <Group justify="space-between" wrap="nowrap">
                  <Text size="sm" fw={600} lineClamp={1}>
                    {s.name}
                  </Text>
                  <StatusChip status={s.status} />
                </Group>
                {s.detail && (
                  <Text size="xs" c="dimmed" lineClamp={2}>
                    {s.detail}
                  </Text>
                )}
              </div>
            ))}
          </SimpleGrid>
        ) : (
          <Text size="sm" c="dimmed">
            Add a Cloudera Manager connection on Data sources to see service health.
          </Text>
        )}
      </Paper>
      <Paper className="rv-card" p="md">
        <Title order={4} mb={8}>
          Ingest throughput, last 3 hours
        </Title>
        <Area points={o.throughput_series} />
      </Paper>
      <div className="lv-split">
        <Paper className="rv-card" p="md">
          <Group justify="space-between" mb={8}>
            <Title order={4}>Needs attention</Title>
            <Button size="compact-sm" variant="subtle" onClick={() => onTab('pipelines', {status: 'fail,warn'})}>
              All
            </Button>
          </Group>
          {attention.data?.items.length ? (
            <SimpleGrid cols={{base: 1, md: 2}} spacing="sm">
              {attention.data.items.map((p) => (
                <PipelineCard key={p.id} p={p} />
              ))}
            </SimpleGrid>
          ) : (
            <Text size="sm" c="dimmed">
              Nothing failing or degraded.
            </Text>
          )}
        </Paper>
        <Paper className="rv-card" p="md">
          <Title order={4} mb={8}>
            Everything the monitor tracks
          </Title>
          <Table verticalSpacing={4} highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Kind</Table.Th>
                <Table.Th ta="right">Total</Table.Th>
                <Table.Th ta="right">Failing</Table.Th>
                <Table.Th ta="right">Degraded</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {o.kinds.map((k) => (
                <Table.Tr key={k.kind} style={{cursor: 'pointer'}} onClick={() => onTab('jobs', {kind: k.kind})}>
                  <Table.Td style={{whiteSpace: 'nowrap'}}>{k.label}</Table.Td>
                  <Table.Td ta="right">{k.total}</Table.Td>
                  <Table.Td ta="right" c={k.fail ? 'var(--rv-blocked)' : 'dimmed'}>
                    {k.fail}
                  </Table.Td>
                  <Table.Td ta="right" c={k.warn ? 'var(--rv-review)' : 'dimmed'}>
                    {k.warn}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Paper>
      </div>
      <Paper className="rv-card" p="md">
        <Group justify="space-between" mb={4}>
          <Title order={4}>Recent events</Title>
          <Button size="compact-sm" variant="subtle" onClick={() => onTab('events')}>
            All events
          </Button>
        </Group>
        {o.events.length ? (
          o.events.map((e) => (
            <div key={e.id} onClick={() => e.asset_id && onAsset(e.asset_id)} style={{cursor: e.asset_id ? 'pointer' : undefined}}>
              <EventRow e={e} />
            </div>
          ))
        ) : (
          <Text size="sm" c="dimmed">
            No changes since the monitor started.
          </Text>
        )}
      </Paper>
    </Stack>
  );
}

function PipelinesTab({initialStatus}: {initialStatus: string}) {
  const [q, setQ] = useState('');
  const [status, setStatus] = useState(initialStatus);
  const [sort, setSort] = useState('status');
  const [page, setPage] = useState(1);
  const size = 24;
  const r = useClusterQuery<Paged<PipelineRow>>('pipelines', '/api/monitor/pipelines', {q, status, sort, page, size});
  return (
    <Stack gap="md">
      <Group gap="sm" wrap="wrap">
        <TextInput leftSection={<IconSearch size={16} />} placeholder="Search pipelines, jobs, topics, owners" value={q} onChange={(e) => (setQ(e.currentTarget.value), setPage(1))} w={340} />
        <SegmentedControl size="sm" data={STATUS_FILTER.map((s) => ({...s, value: s.value || 'all'}))} value={status || 'all'} onChange={(v) => (setStatus(v === 'all' ? '' : v), setPage(1))} />
        <Select
          size="sm"
          w={170}
          allowDeselect={false}
          value={sort}
          onChange={(v) => setSort(v ?? 'status')}
          data={[
            {value: 'status', label: 'Worst first'},
            {value: 'name', label: 'Name'},
            {value: 'throughput', label: 'Throughput'},
            {value: 'lag', label: 'Lag'},
            {value: 'size', label: 'Size'},
          ]}
          aria-label="Sort pipelines"
        />
        <Text size="sm" c="dimmed">
          {r.data ? `${r.data.total} pipelines` : ''}
        </Text>
      </Group>
      {r.isLoading ? (
        <Loading label="Reading pipelines" />
      ) : r.error ? (
        <ErrorBox error={r.error} />
      ) : r.data?.items.length ? (
        <SimpleGrid cols={{base: 1, sm: 2, lg: 3}} spacing="sm">
          {r.data.items.map((p) => (
            <PipelineCard key={p.id} p={p} />
          ))}
        </SimpleGrid>
      ) : (
        <Text c="dimmed">No pipelines match.</Text>
      )}
      {r.data && r.data.total > size && <Pagination total={Math.ceil(r.data.total / size)} value={page} onChange={setPage} />}
    </Stack>
  );
}

function JobsTab({initialKind, onAsset}: {initialKind: string; onAsset: (id: string) => void}) {
  const [q, setQ] = useState('');
  const [kind, setKind] = useState<string | null>(initialKind || null);
  const [status, setStatus] = useState('');
  const [sort, setSort] = useState('status');
  const [page, setPage] = useState(1);
  const size = 50;
  const r = useClusterQuery<Paged<JobRow>>('jobs', '/api/monitor/jobs', {q, kind, status, sort, page, size});
  return (
    <Stack gap="md">
      <Group gap="sm" wrap="wrap">
        <TextInput leftSection={<IconSearch size={16} />} placeholder="Search names, owners, ids" value={q} onChange={(e) => (setQ(e.currentTarget.value), setPage(1))} w={300} />
        <Select size="sm" w={180} placeholder="Every kind" clearable value={kind} onChange={(v) => (setKind(v), setPage(1))} data={Object.entries(KIND_LABEL).map(([value, label]) => ({value, label}))} aria-label="Kind" />
        <SegmentedControl size="sm" data={STATUS_FILTER.map((s) => ({...s, value: s.value || 'all'}))} value={status || 'all'} onChange={(v) => (setStatus(v === 'all' ? '' : v), setPage(1))} />
        <Select
          size="sm"
          w={150}
          allowDeselect={false}
          value={sort}
          onChange={(v) => setSort(v ?? 'status')}
          data={[
            {value: 'status', label: 'Worst first'},
            {value: 'name', label: 'Name'},
            {value: 'kind', label: 'Kind'},
            {value: 'started', label: 'Started'},
            {value: 'owner', label: 'Owner'},
          ]}
          aria-label="Sort jobs"
        />
        <Text size="sm" c="dimmed">
          {r.data ? `${r.data.total} jobs and assets` : ''}
        </Text>
      </Group>
      {r.isLoading ? (
        <Loading label="Reading jobs" />
      ) : r.error ? (
        <ErrorBox error={r.error} />
      ) : (
        <Paper className="rv-card" p={0} style={{overflowX: 'auto'}}>
          <Table highlightOnHover verticalSpacing="xs" miw={820}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Status</Table.Th>
                <Table.Th>Name</Table.Th>
                <Table.Th>Kind</Table.Th>
                <Table.Th>Now</Table.Th>
                <Table.Th>Pipeline</Table.Th>
                <Table.Th>Owner</Table.Th>
                <Table.Th>Updated</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {r.data?.items.map((a) => (
                <Table.Tr key={a.id} style={{cursor: 'pointer'}} onClick={() => onAsset(a.id)}>
                  <Table.Td>
                    <StatusChip status={a.status} />
                  </Table.Td>
                  <Table.Td fw={600} style={{overflowWrap: 'anywhere'}}>
                    {a.name}
                  </Table.Td>
                  <Table.Td style={{whiteSpace: 'nowrap'}}>{a.kind_label}</Table.Td>
                  <Table.Td>
                    <Text size="sm" c="dimmed" lineClamp={1}>
                      {a.line}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    {a.pipeline_id && (
                      <Anchor component={Link} to={`/live/pipeline?id=${encodeURIComponent(a.pipeline_id)}`} size="sm" onClick={(e) => e.stopPropagation()}>
                        {a.pipeline}
                      </Anchor>
                    )}
                  </Table.Td>
                  <Table.Td>{a.owner}</Table.Td>
                  <Table.Td>
                    <Text size="xs" c="dimmed">
                      {agoSec(a.updated)}
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Paper>
      )}
      {r.data && r.data.total > size && <Pagination total={Math.ceil(r.data.total / size)} value={page} onChange={setPage} />}
    </Stack>
  );
}

function EventsTab({onAsset}: {onAsset: (id: string) => void}) {
  const [severity, setSeverity] = useState('');
  const [page, setPage] = useState(1);
  const size = 50;
  const r = useClusterQuery<Paged<ClusterEvent>>('events', '/api/monitor/events', {severity, page, size});
  return (
    <Stack gap="md">
      <Group gap="sm">
        <SegmentedControl
          size="sm"
          value={severity || 'all'}
          onChange={(v) => (setSeverity(v === 'all' ? '' : v), setPage(1))}
          data={[
            {value: 'all', label: 'All'},
            {value: 'critical', label: 'Critical'},
            {value: 'warning', label: 'Warning'},
            {value: 'recovered', label: 'Recovered'},
          ]}
        />
        <Text size="sm" c="dimmed">
          {r.data ? `${r.data.total} events` : ''}
        </Text>
      </Group>
      {r.isLoading ? (
        <Loading label="Reading events" />
      ) : r.error ? (
        <ErrorBox error={r.error} />
      ) : (
        <Paper className="rv-card" p="md">
          {r.data?.items.length ? (
            r.data.items.map((e) => (
              <div key={e.id} onClick={() => e.asset_id && onAsset(e.asset_id)} style={{cursor: e.asset_id ? 'pointer' : undefined}}>
                <EventRow e={e} />
              </div>
            ))
          ) : (
            <Text size="sm" c="dimmed">
              No events yet. The monitor records a change when a job fails, degrades or recovers.
            </Text>
          )}
        </Paper>
      )}
      {r.data && r.data.total > size && <Pagination total={Math.ceil(r.data.total / size)} value={page} onChange={setPage} />}
    </Stack>
  );
}

/** Live cluster: every pipeline and job on the cluster (Cluster Monitor's pages). Routed only while live monitoring is on. */
export function LiveClusterPage() {
  const [params, setParams] = useSearchParams();
  const [asset, setAsset] = useAssetParam();
  const tab = params.get('tab') || 'overview';
  const overview = useClusterQuery<Overview>('overview', '/api/monitor/overview');
  const go = (t: string, extra: Record<string, string> = {}) => setParams(new URLSearchParams({tab: t, ...extra}));
  return (
    <Stack>
      <PageHeader
        title="Live cluster"
        subtitle={
          <>
            Every pipeline and job on your Cloudera cluster, read-only. {overview.data ? `${MODE_LABEL[overview.data.mode] ?? overview.data.mode}.` : ''}
          </>
        }
      />
      <Tabs value={tab} onChange={(v) => go(v ?? 'overview')} keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="overview">Overview</Tabs.Tab>
          <Tabs.Tab value="pipelines">Pipelines</Tabs.Tab>
          <Tabs.Tab value="jobs">Jobs and assets</Tabs.Tab>
          <Tabs.Tab value="events">Events</Tabs.Tab>
          <Tabs.Tab value="sources">Data sources</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="overview" pt="md">
          <OverviewTab onAsset={setAsset} onTab={go} />
        </Tabs.Panel>
        <Tabs.Panel value="pipelines" pt="md">
          <PipelinesTab initialStatus={params.get('status') ?? ''} />
        </Tabs.Panel>
        <Tabs.Panel value="jobs" pt="md">
          <JobsTab initialKind={params.get('kind') ?? ''} onAsset={setAsset} />
        </Tabs.Panel>
        <Tabs.Panel value="events" pt="md">
          <EventsTab onAsset={setAsset} />
        </Tabs.Panel>
        <Tabs.Panel value="sources" pt="md">
          <LiveSources />
        </Tabs.Panel>
      </Tabs>
      <AssetDrawer id={asset} onClose={() => setAsset(null)} onOpen={setAsset} />
    </Stack>
  );
}

/** One pipeline, any pipeline: the same flow, replay and diagnosis as a use case's Live tab. */
export function LivePipelinePage() {
  const [params] = useSearchParams();
  const id = params.get('id') ?? '';
  const [asset, setAsset] = useAssetParam();
  const navigate = useNavigate();
  const copilot = useCopilot();
  const r = useClusterQuery<PipelineView>('pipeline', '/api/monitor/pipeline', {id});
  if (r.isLoading) return <Loading label="Reading the pipeline" />;
  if (r.error || !r.data) return <ErrorBox error={r.error} />;
  const v = r.data;
  const p = v.pipeline;
  return (
    <Stack gap="md">
      <Group>
        <Button variant="subtle" size="compact-sm" leftSection={<IconArrowLeft size={14} />} onClick={() => navigate('/live?tab=pipelines')}>
          Pipelines
        </Button>
      </Group>
      <PageHeader
        title={p.name}
        subtitle={
          <>
            {p.n_assets} parts · {p.services.join(', ')}
            {p.owner ? ` · ${p.owner}` : ''}
            {p.source === 'demo' ? ' · demo' : ''}
            {v.truncated ? ` · showing the ${v.assets.length} most urgent parts` : ''}
          </>
        }
        actions={
          <>
            <StatusChip status={p.status} />
            <Button variant="default" leftSection={<IconMessageCircle size={16} />} onClick={() => copilot.ask(`What is the live health of the ${p.name} pipeline, and what should we do about any problem?`)}>
              Ask Monjez
            </Button>
            <LinkToCase kind="pipeline" pattern={p.name} what={`the ${p.name} pipeline`} />
          </>
        }
      />
      <LiveBody
        data={v}
        onAsset={(a) => (
          <Button size="xs" variant="default" onClick={() => setAsset(a.id)}>
            More about this {a.kind_label}
          </Button>
        )}
        side={
          <Paper className="rv-card" p="md">
            <Title order={4}>Feeds use cases</Title>
            {v.linked_cases.length ? (
              v.linked_cases.map((c) => (
                <div key={c.id} className="lv-row">
                  <Anchor component={Link} to={`/use-cases/${c.id}?tab=live`} size="sm">
                    {c.name}
                  </Anchor>
                  <Badge variant="light" size="sm">
                    linked
                  </Badge>
                </div>
              ))
            ) : (
              <Text size="sm" c="dimmed" mt={4}>
                Not linked to a use case yet. Use "Link to use case" above.
              </Text>
            )}
          </Paper>
        }
      />
      <AssetDrawer id={asset} onClose={() => setAsset(null)} onOpen={setAsset} />
    </Stack>
  );
}
