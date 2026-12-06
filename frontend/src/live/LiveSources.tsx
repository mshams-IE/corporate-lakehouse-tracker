import {Alert, Badge, Button, Checkbox, Group, Modal, Paper, PasswordInput, Select, Stack, Switch, Table, Text, TextInput, Title} from '@mantine/core';
import {IconPlus} from '@tabler/icons-react';
import {useState} from 'react';
import {del, post, put} from '../api';
import {ErrorBox, Loading} from '../components/ui';
import {useAction, useCan} from '../lib/hooks';
import {MODE_LABEL, useClusterQuery, type Collector, type Connection, type SourcesView} from './cluster';
import {StatusChip} from './LiveBits';
import {agoSec} from './live';

const AUTH = [
  {value: 'basic', label: 'Workload user and password (cdp-proxy-api)'},
  {value: 'bearer', label: 'Knox token as Bearer (cdp-proxy-token)'},
  {value: 'token', label: 'Knox token as basic "Token" user'},
  {value: 'passcode', label: 'Knox passcode token'},
];

interface TestResult {
  ok: boolean;
  error?: string;
  items?: number;
  links?: number;
  services?: number;
  sample?: string[];
  took_ms?: number;
}

function TestOutcome({r}: {r: TestResult}) {
  return r.ok ? (
    <Alert color="green" title="Connected">
      Found {r.items} items, {r.links} links and {r.services} services in {r.took_ms} ms.
      {r.sample?.length ? ` For example: ${r.sample.join(', ')}.` : ''}
    </Alert>
  ) : (
    <Alert color="red" title="Could not connect">
      {r.error}
    </Alert>
  );
}

function HubForm({services, onDone}: {services: Record<string, string>; onDone: () => void}) {
  const [f, setF] = useState({base: '', name: '', services: ['cm', 'nifi'], auth: 'basic', user: '', secret: '', ca_file: ''});
  const save = useAction(() => post('/api/monitor/sources/hub', f), {ok: 'Data Hub added', onDone});
  const set = (k: string) => (e: {currentTarget: {value: string}}) => setF({...f, [k]: e.currentTarget.value});
  return (
    <Stack>
      <Text size="sm" c="dimmed">
        Paste the hub's gateway URL (any URL from its Endpoints page), tick the services it runs and sign in. Each service becomes one connection with the same sign-in. The monitor only reads (GET calls).
      </Text>
      <TextInput label="Gateway URL" required placeholder="https://<gateway-host>/<hub-name>" value={f.base} onChange={set('base')} />
      <TextInput label="Name" placeholder="taken from the URL if empty" value={f.name} onChange={set('name')} />
      <Checkbox.Group label="Services on this hub" value={f.services} onChange={(v) => setF({...f, services: v})}>
        <Group mt={6} gap="md">
          {Object.entries(services).map(([k, label]) => (
            <Checkbox key={k} value={k} label={label} />
          ))}
        </Group>
      </Checkbox.Group>
      <Select label="Sign-in" data={AUTH} value={f.auth} allowDeselect={false} onChange={(v) => setF({...f, auth: v ?? 'basic'})} />
      {f.auth === 'basic' && <TextInput label="Workload user" placeholder="workload user name" value={f.user} onChange={set('user')} />}
      <PasswordInput label={f.auth === 'basic' ? 'Workload password' : 'Token'} value={f.secret} onChange={set('secret')} description="Kept on the server only, never shown again." />
      <TextInput label="CA file (optional)" placeholder="/home/cdsw/ca.crt" value={f.ca_file} onChange={set('ca_file')} />
      <Group justify="flex-end">
        <Button variant="default" onClick={onDone}>
          Cancel
        </Button>
        <Button disabled={!f.base || !f.services.length} loading={save.isPending} onClick={() => save.mutate(undefined)}>
          Add Data Hub
        </Button>
      </Group>
    </Stack>
  );
}

function ConnectionForm({c, services, onDone}: {c: Connection; services: Record<string, string>; onDone: () => void}) {
  const [f, setF] = useState({...c, secret: '', user: c.user ?? '', smm_url: c.smm_url ?? '', ca_file: c.ca_file ?? ''});
  const [result, setResult] = useState<TestResult | null>(null);
  const body = {id: f.id, service: f.service, name: f.name, url: f.url, auth: f.auth, user: f.user || null, secret: f.secret || null, smm_url: f.smm_url || null, ca_file: f.ca_file || null, enabled: f.enabled};
  const save = useAction(() => put('/api/monitor/sources', body), {ok: 'Connection saved', onDone});
  const test = useAction(() => post<TestResult>('/api/monitor/sources/test', body), {onDone: setResult});
  const set = (k: string) => (e: {currentTarget: {value: string}}) => setF({...f, [k]: e.currentTarget.value});
  return (
    <Stack>
      <Group grow>
        <Select label="Service" data={Object.entries(services).map(([value, label]) => ({value, label}))} value={f.service} allowDeselect={false} onChange={(v) => setF({...f, service: v ?? f.service})} />
        <TextInput label="Name" value={f.name} onChange={set('name')} />
      </Group>
      <TextInput label="URL" value={f.url} onChange={set('url')} placeholder="https://<gateway-host>/<hub>/cdp-proxy-api/..." />
      {f.service === 'kafka' && <TextInput label="SMM URL (for consumer lag)" value={f.smm_url} onChange={set('smm_url')} placeholder="https://<gateway-host>/<hub>/cdp-proxy-api/smm-api" />}
      <Select label="Sign-in" data={AUTH} value={f.auth} allowDeselect={false} onChange={(v) => setF({...f, auth: v ?? 'basic'})} />
      {f.auth === 'basic' && <TextInput label="Workload user" value={f.user} onChange={set('user')} />}
      <PasswordInput label={f.auth === 'basic' ? 'Workload password' : 'Token'} value={f.secret} onChange={set('secret')} placeholder={c.has_secret ? 'Saved. Leave empty to keep it.' : ''} />
      <TextInput label="CA file (optional)" value={f.ca_file} onChange={set('ca_file')} placeholder="/home/cdsw/ca.crt" />
      <Switch label="Collect from this connection" checked={f.enabled} onChange={(e) => setF({...f, enabled: e.currentTarget.checked})} />
      {result && <TestOutcome r={result} />}
      <Group justify="flex-end">
        <Button variant="default" loading={test.isPending} onClick={() => test.mutate(undefined)}>
          Test
        </Button>
        <Button loading={save.isPending} onClick={() => save.mutate(undefined)}>
          Save
        </Button>
      </Group>
    </Stack>
  );
}

function collectorFor(list: Collector[], name: string) {
  return list.find((c) => c.name === name);
}

/** Data sources: connections to Data Hubs (Managers change them, no restart), demo data and collector results. */
export function LiveSources() {
  const can = useCan();
  const q = useClusterQuery<SourcesView>('sources', '/api/monitor/sources', {}, 10_000);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Connection | null>(null);
  const [tested, setTested] = useState<Record<string, TestResult>>({});
  const remove = useAction((id: string) => del(`/api/monitor/sources/${id}`), {ok: 'Connection deleted'});
  const test = useAction((c: Connection) => post<TestResult>('/api/monitor/sources/test', {id: c.id, service: c.service, name: c.name, url: c.url, auth: c.auth, user: c.user, smm_url: c.smm_url || null, ca_file: c.ca_file}), {
    onDone: () => undefined,
  });
  const demo = useAction((b: {action: 'load' | 'remove'; size?: string}) => post('/api/monitor/demo', b), {ok: 'Demo data updated'});
  if (q.isLoading) return <Loading label="Reading data sources" />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const s = q.data;
  const rows = [...s.connections, ...s.environment];
  return (
    <Stack gap="md">
      <Paper className="rv-card" p="md">
        <Group justify="space-between" mb="xs" wrap="wrap">
          <div>
            <Title order={4}>Connections</Title>
            <Text size="sm" c="dimmed">
              {MODE_LABEL[s.mode] ?? s.mode}. Changes apply at once, without a restart.{!can.manager && ' Only Managers can change connections.'}
            </Text>
          </div>
          {can.manager && (
            <Button leftSection={<IconPlus size={16} />} onClick={() => setAdding(true)}>
              Add a Data Hub or cluster
            </Button>
          )}
        </Group>
        {s.problems.map((p) => (
          <Alert key={p} color="red" mb="xs">
            {p}
          </Alert>
        ))}
        {rows.length ? (
          <div style={{overflowX: 'auto'}}>
            <Table verticalSpacing="xs" miw={780}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Connection</Table.Th>
                  <Table.Th>URL</Table.Th>
                  <Table.Th>Sign-in</Table.Th>
                  <Table.Th>Last run</Table.Th>
                  <Table.Th />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {rows.map((c) => {
                  const col = collectorFor(s.collectors, c.collector);
                  const t = tested[c.id];
                  return (
                    <Table.Tr key={c.collector + c.origin}>
                      <Table.Td>
                        <Text size="sm" fw={600}>
                          {c.name}
                        </Text>
                        <Text size="xs" c="dimmed">
                          {s.services[c.service] ?? c.service}
                          {c.origin === 'environment' && ' · from environment variables'}
                          {c.enabled === false && ' · paused'}
                        </Text>
                      </Table.Td>
                      <Table.Td>
                        <Text size="xs" c="dimmed" style={{overflowWrap: 'anywhere'}}>
                          {c.url}
                        </Text>
                      </Table.Td>
                      <Table.Td>
                        <Text size="xs">
                          {c.auth}
                          {c.user ? ` · ${c.user}` : ''}
                          {c.origin === 'app' && (c.has_secret ? ' · secret saved' : ' · no secret')}
                        </Text>
                      </Table.Td>
                      <Table.Td>
                        {col ? (
                          <Stack gap={2} align="flex-start">
                            <StatusChip status={col.ok ? 'ok' : 'fail'} label={col.ok ? `${col.items ?? 0} items` : 'Failed'} />
                            <Text size="xs" c="dimmed" lineClamp={2} title={col.error ?? ''}>
                              {col.ok ? agoSec(col.last_run) : col.error}
                            </Text>
                          </Stack>
                        ) : (
                          <Text size="xs" c="dimmed">
                            Not run yet
                          </Text>
                        )}
                        {t && (
                          <Text size="xs" c={t.ok ? 'var(--rv-ok)' : 'var(--rv-blocked)'}>
                            Test: {t.ok ? `ok, ${t.items} items` : t.error}
                          </Text>
                        )}
                      </Table.Td>
                      <Table.Td>
                        {can.manager && c.origin === 'app' && (
                          <Group gap={4} justify="flex-end" wrap="nowrap">
                            <Button size="compact-sm" variant="subtle" loading={test.isPending && test.variables?.id === c.id} onClick={() => test.mutate(c, {onSuccess: (r) => setTested((x) => ({...x, [c.id]: r}))})}>
                              Test
                            </Button>
                            <Button size="compact-sm" variant="subtle" onClick={() => setEditing(c)}>
                              Edit
                            </Button>
                            <Button
                              size="compact-sm"
                              variant="subtle"
                              color="red"
                              onClick={() => {
                                if (window.confirm(`Delete the ${c.name} ${c.service} connection? Its data leaves the monitor.`)) remove.mutate(c.id);
                              }}
                            >
                              Delete
                            </Button>
                          </Group>
                        )}
                      </Table.Td>
                    </Table.Tr>
                  );
                })}
              </Table.Tbody>
            </Table>
          </div>
        ) : (
          <Text size="sm" c="dimmed">
            No connections yet{s.usecase_demo ? ', so the sample use cases show demo pipelines' : ''}. Add a Data Hub to monitor your cluster.
          </Text>
        )}
      </Paper>

      <Paper className="rv-card" p="md">
        <Title order={4}>Demo data</Title>
        <Text size="sm" c="dimmed" mb="sm">
          {s.demo ? `A made-up ${s.demo.size} cluster is loaded (${s.counts.demo ?? 0} demo items).` : 'Load a made-up cluster to explore every page. Removing it deletes only demo items.'}
          {s.usecase_demo && ' The sample use cases also show their own demo pipelines until a connection is added.'}
        </Text>
        {can.manager && (
          <Group gap="xs">
            {s.demo_sizes.map((size) => (
              <Button key={size} variant="default" loading={demo.isPending && demo.variables?.size === size} onClick={() => demo.mutate({action: 'load', size})}>
                {s.demo ? 'Reload' : 'Load'} {size}
              </Button>
            ))}
            {s.demo && (
              <Button variant="subtle" color="red" loading={demo.isPending && demo.variables?.action === 'remove'} onClick={() => demo.mutate({action: 'remove'})}>
                Remove demo data
              </Button>
            )}
          </Group>
        )}
      </Paper>

      <Paper className="rv-card" p="md">
        <Title order={4} mb="xs">
          Collector results
        </Title>
        {s.collectors.length ? (
          <Table verticalSpacing={4}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Collector</Table.Th>
                <Table.Th>Result</Table.Th>
                <Table.Th ta="right">Items</Table.Th>
                <Table.Th ta="right">Took</Table.Th>
                <Table.Th>Last run</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {s.collectors.map((c) => (
                <Table.Tr key={c.name}>
                  <Table.Td>{c.name}</Table.Td>
                  <Table.Td>
                    {c.ok ? (
                      <Badge color="green" variant="light">
                        ok
                      </Badge>
                    ) : (
                      <Text size="xs" c="var(--rv-blocked)">
                        {c.error || 'failed'}
                      </Text>
                    )}
                  </Table.Td>
                  <Table.Td ta="right">{c.items ?? ''}</Table.Td>
                  <Table.Td ta="right">{c.duration_ms != null ? `${c.duration_ms} ms` : ''}</Table.Td>
                  <Table.Td>
                    <Text size="xs" c="dimmed">
                      {agoSec(c.last_run)}
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        ) : (
          <Text size="sm" c="dimmed">
            Collectors run once a connection is added.
          </Text>
        )}
      </Paper>

      <Modal opened={adding} onClose={() => setAdding(false)} title="Add a Data Hub or cluster" size="lg">
        {adding && <HubForm services={s.services} onDone={() => setAdding(false)} />}
      </Modal>
      <Modal opened={!!editing} onClose={() => setEditing(null)} title={editing ? `Edit ${editing.name} (${editing.service})` : ''} size="lg">
        {editing && <ConnectionForm c={editing} services={s.services} onDone={() => setEditing(null)} />}
      </Modal>
    </Stack>
  );
}
