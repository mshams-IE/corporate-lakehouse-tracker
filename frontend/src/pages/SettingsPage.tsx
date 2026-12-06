import {Accordion, ActionIcon, Alert, Badge, Button, Checkbox, FileButton, Group, Modal, MultiSelect, NumberInput, Paper, Select, Stack, Switch, Table, Tabs, Text, Textarea, TextInput, Title} from '@mantine/core';
import {IconPlus, IconTrash} from '@tabler/icons-react';
import {useQuery} from '@tanstack/react-query';
import {useEffect, useState} from 'react';
import {del, download, get, post, put, upload} from '../api';
import {useSearchParams} from 'react-router-dom';
import {BrandSettings} from '../components/BrandSetup';
import {LiveSwitch} from '../live/LiveSwitch';
import {EmptyState, ErrorBox, Loading, PageHeader} from '../components/ui';
import {notifyError, useAction, useAppState, useCan} from '../lib/hooks';
import type {CustomFieldDef, SavedView, SettingsData, StageConfig} from '../types';

export function SettingsPage() {
  const can = useCan();
  const settings = useQuery({queryKey: ['settings'], queryFn: () => get<SettingsData>('/api/settings')});
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab') || 'general';
  if (settings.isLoading) return <Loading />;
  if (settings.error || !settings.data) return <ErrorBox error={settings.error} />;
  const s = settings.data;
  return (
    <Stack>
      <PageHeader title="Settings" subtitle={can.manager ? 'Brand, lifecycle, alerts, people and data for this workspace.' : 'Read-only. Ask a Manager to change settings.'} />
      <Tabs
        value={tab}
        onChange={(v) => {
          const next = new URLSearchParams(params);
          next.set('tab', v ?? 'general');
          setParams(next, {replace: true});
        }}
        keepMounted={false}
      >
        <Tabs.List>
          <Tabs.Tab value="general">General</Tabs.Tab>
          <Tabs.Tab value="brand">Brand</Tabs.Tab>
          <Tabs.Tab value="lifecycle">Lifecycle</Tabs.Tab>
          <Tabs.Tab value="people">People and roles</Tabs.Tab>
          <Tabs.Tab value="fields">Fields and views</Tabs.Tab>
          <Tabs.Tab value="blueprint">Reference architecture</Tabs.Tab>
          <Tabs.Tab value="data">Data</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="general" pt="md">
          <General s={s} />
        </Tabs.Panel>
        <Tabs.Panel value="brand" pt="md">
          <BrandSettings />
        </Tabs.Panel>
        <Tabs.Panel value="lifecycle" pt="md">
          <Lifecycle s={s} />
        </Tabs.Panel>
        <Tabs.Panel value="people" pt="md">
          <People s={s} />
        </Tabs.Panel>
        <Tabs.Panel value="fields" pt="md">
          <FieldsAndViews />
        </Tabs.Panel>
        <Tabs.Panel value="blueprint" pt="md">
          <Blueprint s={s} />
        </Tabs.Panel>
        <Tabs.Panel value="data" pt="md">
          <DataTab />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}

const THRESHOLD_LABELS: Record<string, string> = {
  stale_days: 'Days without an update before a use case is stale',
  intake_days: 'Days in Intake before triage is overdue',
  target_warning_days: 'Days before a target date to warn',
  dependency_age_days: 'Days before an open dependency is aging',
  value_checkin_days: 'Days between value check-ins for live use cases',
  budget_alert_pct: 'Budget used (%) that triggers an alert',
  capacity_weeks: 'Weeks ahead to check for overload',
};

function General({s}: {s: SettingsData}) {
  const can = useCan();
  const [budget, setBudget] = useState<number | string>(s.budget);
  const [thresholds, setThresholds] = useState<Record<string, number | string>>(s.thresholds);
  const saveBudget = useAction(() => put('/api/settings/budget', {budget: Number(budget)}), {ok: 'Budget saved'});
  const saveThresholds = useAction(() => put('/api/settings/thresholds', {thresholds: Object.fromEntries(Object.entries(thresholds).map(([k, v]) => [k, Number(v)]))}), {ok: 'Thresholds saved'});
  const test = useAction(() => post<{text: string; structured_output: boolean; model: string}>('/api/ai/test'), {silent: false});
  return (
    <Stack>
      <Paper withBorder p="md">
        <Title order={5}>Effort budget</Title>
        <Group align="flex-end" mt="xs">
          <NumberInput label="Total person-days" min={0} value={budget} onChange={setBudget} disabled={!can.manager} />
          <Button disabled={!can.manager} loading={saveBudget.isPending} onClick={() => saveBudget.mutate(undefined)}>
            Save
          </Button>
        </Group>
      </Paper>
      <Paper withBorder p="md">
        <Title order={5}>Alert thresholds</Title>
        <Text size="sm" c="dimmed" mb="xs">
          These control when alerts appear on Today.
        </Text>
        <Stack gap="xs" maw={520}>
          {Object.keys(s.threshold_defaults).map((k) => (
            <NumberInput key={k} label={THRESHOLD_LABELS[k] ?? k} min={0} value={thresholds[k] ?? s.threshold_defaults[k]} onChange={(v) => setThresholds((t) => ({...t, [k]: v}))} disabled={!can.manager} description={`Default ${s.threshold_defaults[k]}`} />
          ))}
        </Stack>
        <Group mt="sm">
          <Button disabled={!can.manager} loading={saveThresholds.isPending} onClick={() => saveThresholds.mutate(undefined)}>
            Save thresholds
          </Button>
          <Button variant="subtle" disabled={!can.manager} onClick={() => setThresholds(s.threshold_defaults)}>
            Reset to defaults
          </Button>
        </Group>
      </Paper>
      <Paper withBorder p="md">
        <Title order={5}>AI connection</Title>
        <Text size="sm" mt={4}>
          Endpoint: <Text span fw={600}>{s.ai.endpoint || 'not set'}</Text>
        </Text>
        <Text size="sm">
          Model: <Text span fw={600}>{s.ai.model || 'not set'}</Text>
        </Text>
        <Text size="sm">
          Credentials: <Text span fw={600}>{s.ai.token_source || 'none found'}</Text> · Embeddings: <Text span fw={600}>{s.ai.embed_configured ? 'on' : 'off'}</Text>
        </Text>
        <Text size="xs" c="dimmed" mt={4}>
          Set CAII_BASE_URL and CAII_MODEL as project environment variables in Cloudera AI. The token is read from the Workbench session automatically.
        </Text>
        <Group mt="sm">
          <Button variant="default" disabled={!can.manager || !s.ai.configured} loading={test.isPending} onClick={() => test.mutate(undefined)}>
            Test connection
          </Button>
        </Group>
        {test.data && (
          <Alert color="accent" mt="sm" title="Connected">
            {test.data.model} replied "{test.data.text.trim()}". Structured output {test.data.structured_output ? 'works.' : 'is not available; the app falls back to plain JSON parsing.'}
          </Alert>
        )}
      </Paper>
      <LiveSwitch />
    </Stack>
  );
}

function StageEditor({stage, exitChoices}: {stage: StageConfig; exitChoices: {value: string; label: string}[]}) {
  const can = useCan();
  const [sla, setSla] = useState<number | string>(stage.sla_days ?? '');
  const [exit, setExit] = useState<string[]>(stage.required_exit_fields);
  const [items, setItems] = useState(stage.checklist_template);
  const [apply, setApply] = useState(false);
  const save = useAction(
    () => put<{items_added: number}>(`/api/settings/stages/${encodeURIComponent(stage.name)}`, {sla_days: sla === '' ? null : Number(sla), required_exit_fields: exit, checklist_template: items, apply_to_existing: apply}),
    {ok: (r) => (r.items_added ? `Saved. Added ${r.items_added} checklist items to existing use cases.` : 'Stage saved')},
  );
  return (
    <Stack>
      <Group align="flex-end">
        <NumberInput label="Expected days in stage (SLA)" min={1} value={sla} onChange={setSla} disabled={!can.manager} placeholder="No SLA" w={220} />
        <MultiSelect label="Required before leaving this stage" data={exitChoices} value={exit} onChange={setExit} disabled={!can.manager} style={{flex: 1}} />
      </Group>
      <Text size="sm" fw={600}>
        Checklist template
      </Text>
      {items.map((it, i) => (
        <Group key={i} wrap="nowrap" align="flex-start">
          <TextInput style={{flex: 1}} placeholder="Step" value={it.title} onChange={(e) => setItems((l) => l.map((x, j) => (j === i ? {...x, title: e.currentTarget.value} : x)))} disabled={!can.manager} />
          <TextInput style={{flex: 1}} placeholder="Hint for the person doing it" value={it.hint} onChange={(e) => setItems((l) => l.map((x, j) => (j === i ? {...x, hint: e.currentTarget.value} : x)))} disabled={!can.manager} />
          <ActionIcon variant="subtle" color="red" aria-label="Remove step" disabled={!can.manager} onClick={() => setItems((l) => l.filter((_, j) => j !== i))}>
            <IconTrash size={16} />
          </ActionIcon>
        </Group>
      ))}
      <Group justify="space-between">
        <Button size="compact-sm" variant="light" leftSection={<IconPlus size={14} />} disabled={!can.manager} onClick={() => setItems((l) => [...l, {title: '', hint: ''}])}>
          Add step
        </Button>
        <Group>
          <Checkbox label="Also add new steps to existing use cases" checked={apply} onChange={(e) => setApply(e.currentTarget.checked)} disabled={!can.manager} />
          <Button disabled={!can.manager} loading={save.isPending} onClick={() => save.mutate(undefined)}>
            Save {stage.name}
          </Button>
        </Group>
      </Group>
    </Stack>
  );
}

function Lifecycle({s}: {s: SettingsData}) {
  return (
    <Stack>
      <Text size="sm" c="dimmed">
        Each stage can have a time expectation, fields that must be filled before moving on, and a checklist that is created for every use case.
      </Text>
      <Accordion variant="separated">
        {s.stages.map((st) => (
          <Accordion.Item key={st.name} value={st.name}>
            <Accordion.Control>
              <Group gap="xs">
                <Text fw={600}>{st.name}</Text>
                <Badge variant="light" color="gray">
                  {st.sla_days ? `${st.sla_days} days` : 'No SLA'}
                </Badge>
                <Badge variant="light" color="gray">
                  {st.checklist_template.length} steps
                </Badge>
              </Group>
            </Accordion.Control>
            <Accordion.Panel>
              <StageEditor stage={st} exitChoices={s.exit_field_choices} />
            </Accordion.Panel>
          </Accordion.Item>
        ))}
      </Accordion>
    </Stack>
  );
}

function People({s}: {s: SettingsData}) {
  const can = useCan();
  const [username, setUsername] = useState('');
  const [role, setRole] = useState<string>('Contributor');
  const [email, setEmail] = useState('');
  const save = useAction((m: {username: string; role: string; email: string}) => put('/api/settings/members', m), {ok: 'Saved', onDone: () => { setUsername(''); setEmail(''); }});
  const remove = useAction((u: string) => del(`/api/settings/members/${encodeURIComponent(u)}`), {ok: 'Removed'});
  return (
    <Stack>
      <Text size="sm" c="dimmed">
        People who open this app in Cloudera AI get a role. Workbench read-only access means Viewer, read-write means Contributor. Usernames listed here override that, and TRACKER_MANAGERS are always Managers.
      </Text>
      {s.managers.length > 0 && (
        <Group gap="xs">
          <Text size="sm">Managers from environment:</Text>
          {s.managers.map((m) => (
            <Badge key={m} variant="outline">
              {m}
            </Badge>
          ))}
        </Group>
      )}
      <Paper withBorder p="md">
        <Table>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Username</Table.Th>
              <Table.Th>Role</Table.Th>
              <Table.Th>Email</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {s.members.map((m) => (
              <Table.Tr key={m.username}>
                <Table.Td>{m.username}</Table.Td>
                <Table.Td>
                  <Select size="xs" w={140} allowDeselect={false} data={['Viewer', 'Contributor', 'Manager']} value={m.role} disabled={!can.manager} onChange={(v) => v && save.mutate({username: m.username, role: v, email: m.email})} aria-label={`Role for ${m.username}`} />
                </Table.Td>
                <Table.Td>{m.email}</Table.Td>
                <Table.Td ta="right">
                  {can.manager && (
                    <ActionIcon variant="subtle" color="red" aria-label={`Remove ${m.username}`} onClick={() => remove.mutate(m.username)}>
                      <IconTrash size={16} />
                    </ActionIcon>
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
        {s.members.length === 0 && <EmptyState title="No role overrides">Everyone gets a role from their Workbench access.</EmptyState>}
        {can.manager && (
          <Group align="flex-end" mt="md">
            <TextInput label="Username" value={username} onChange={(e) => setUsername(e.currentTarget.value)} />
            <Select label="Role" data={['Viewer', 'Contributor', 'Manager']} value={role} onChange={(v) => setRole(v ?? 'Contributor')} allowDeselect={false} w={150} />
            <TextInput label="Email (optional)" value={email} onChange={(e) => setEmail(e.currentTarget.value)} />
            <Button disabled={!username.trim()} loading={save.isPending} onClick={() => save.mutate({username: username.trim(), role, email})}>
              Add
            </Button>
          </Group>
        )}
      </Paper>
    </Stack>
  );
}

function FieldsAndViews() {
  const can = useCan();
  const fields = useQuery({queryKey: ['custom-fields'], queryFn: () => get<CustomFieldDef[]>('/api/custom-fields')});
  const views = useQuery({queryKey: ['views'], queryFn: () => get<SavedView[]>('/api/views')});
  const [label, setLabel] = useState('');
  const [type, setType] = useState('text');
  const key = label.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').replace(/^(\d)/, 'f_$1').slice(0, 40);
  const add = useAction(() => post('/api/custom-fields', {key, label: label.trim(), field_type: type}), {ok: 'Field added', onDone: () => setLabel('')});
  const remove = useAction((k: string) => del(`/api/custom-fields/${k}`), {ok: 'Field removed'});
  const removeView = useAction((id: string) => del(`/api/views/${id}`), {ok: 'View deleted'});
  return (
    <Stack>
      <Paper withBorder p="md">
        <Title order={5}>Custom fields</Title>
        <Text size="sm" c="dimmed">
          Extra columns for your own tracking, such as cost centre or business unit. They appear in the Portfolio grid and in exports.
        </Text>
        <Table mt="xs">
          <Table.Tbody>
            {(fields.data ?? []).map((f) => (
              <Table.Tr key={f.key}>
                <Table.Td>{f.label}</Table.Td>
                <Table.Td>
                  <Badge variant="light" color="gray">
                    {f.field_type}
                  </Badge>
                </Table.Td>
                <Table.Td ta="right">
                  {can.manager && (
                    <ActionIcon variant="subtle" color="red" aria-label={`Remove ${f.label}`} onClick={() => remove.mutate(f.key)}>
                      <IconTrash size={16} />
                    </ActionIcon>
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
        {can.contributor && (
          <Group align="flex-end" mt="sm">
            <TextInput label="New field" placeholder="Cost centre" value={label} onChange={(e) => setLabel(e.currentTarget.value)} />
            <Select label="Type" data={['text', 'number', 'date']} value={type} onChange={(v) => setType(v ?? 'text')} allowDeselect={false} w={120} />
            <Button disabled={!label.trim() || !key} loading={add.isPending} onClick={() => add.mutate(undefined)}>
              Add field
            </Button>
          </Group>
        )}
      </Paper>
      <Paper withBorder p="md">
        <Title order={5}>Saved views</Title>
        {(views.data ?? []).length === 0 && (
          <Text size="sm" c="dimmed">
            Save a view from the Portfolio page.
          </Text>
        )}
        {(views.data ?? []).map((v) => (
          <Group key={v.id} justify="space-between">
            <Text size="sm">
              {v.name} <Text span c="dimmed" size="xs">by {v.owner}</Text>
            </Text>
            {can.contributor && (
              <ActionIcon variant="subtle" color="red" aria-label={`Delete ${v.name}`} onClick={() => removeView.mutate(v.id)}>
                <IconTrash size={16} />
              </ActionIcon>
            )}
          </Group>
        ))}
      </Paper>
    </Stack>
  );
}

function Blueprint({s}: {s: SettingsData}) {
  const can = useCan();
  const [text, setText] = useState(JSON.stringify(s.blueprint, null, 2));
  let error = '';
  try {
    const parsed = JSON.parse(text);
    if (!Array.isArray(parsed.groups)) error = 'Needs a "groups" list';
  } catch {
    error = 'Not valid JSON';
  }
  const save = useAction(() => put('/api/settings/blueprint', {blueprint: JSON.parse(text)}), {ok: 'Blueprint saved'});
  return (
    <Stack>
      <Text size="sm" c="dimmed">
        The component catalog used by the architecture editor on each use case. Groups become lanes; items are components people can add.
      </Text>
      <Textarea autosize minRows={14} maxRows={30} value={text} onChange={(e) => setText(e.currentTarget.value)} disabled={!can.manager} error={error || undefined} styles={{input: {fontFamily: 'ui-monospace, monospace', fontSize: 13}}} aria-label="Blueprint JSON" />
      <Group>
        <Button disabled={!can.manager || !!error} loading={save.isPending} onClick={() => save.mutate(undefined)}>
          Save blueprint
        </Button>
      </Group>
    </Stack>
  );
}

interface LegacyPreview {
  cases: number;
  resources: number;
  entries: number;
  dependencies: number;
  meetings: number;
  reports: number;
  audit: number;
  products: number;
  members: {email: string; role: string; mapped_role: string}[];
}

function DataTab() {
  const can = useCan();
  const {data: state} = useAppState();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<LegacyPreview | null>(null);
  const [map, setMap] = useState<Record<string, string>>({});
  const read = useAction((f: File) => upload<LegacyPreview>('/api/import/legacy/preview', f), {
    onDone: (p) => {
      setPreview(p);
      setMap({});
    },
  });
  const run = useAction(() => upload<{imported: number}>('/api/import/legacy', file!, {member_map: JSON.stringify(Object.fromEntries(Object.entries(map).filter(([, v]) => v.trim())))}), {
    ok: (r) => `Imported ${r.imported} use cases`,
    onDone: () => {
      setPreview(null);
      setFile(null);
    },
  });
  const demo = useAction(() => post('/api/settings/demo'), {ok: 'Demo data loaded'});
  const clearDemo = useAction(() => post('/api/settings/clear-demo'), {ok: 'Demo data removed'});
  const [clearOpen, setClearOpen] = useState(false);
  const [confirmText, setConfirmText] = useState('');
  const clear = useAction(() => post('/api/settings/clear-workspace', {confirm: confirmText}), {
    ok: 'Workspace cleared',
    onDone: () => {
      setClearOpen(false);
      setConfirmText('');
    },
  });
  useEffect(() => () => undefined, []);
  return (
    <Stack>
      <Paper withBorder p="md">
        <Title order={5}>Import a previous workspace file</Title>
        <Text size="sm" c="dimmed">
          Upload the JSON file exported from the earlier version of this tracker. Use cases, team, effort, dependencies, reports and the audit history are brought across.
        </Text>
        <Group mt="xs">
          <FileButton accept=".json,application/json" onChange={(f) => { if (f) { setFile(f); read.mutate(f); } }}>
            {(props) => (
              <Button variant="default" disabled={!can.manager} loading={read.isPending} {...props}>
                Choose file
              </Button>
            )}
          </FileButton>
          {file && <Text size="sm">{file.name}</Text>}
        </Group>
        {preview && (
          <Stack mt="md">
            <Group gap="xs">
              {(['cases', 'resources', 'entries', 'dependencies', 'meetings', 'reports', 'audit', 'products'] as const).map((k) => (
                <Badge key={k} variant="light">
                  {preview[k]} {k}
                </Badge>
              ))}
            </Group>
            {preview.members.length > 0 && (
              <>
                <Text size="sm" fw={600}>
                  Match people to Workbench usernames
                </Text>
                <Text size="xs" c="dimmed">
                  Leave a username blank to skip that person.
                </Text>
                {preview.members.map((m) => (
                  <Group key={m.email} wrap="nowrap">
                    <Text size="sm" w={260}>
                      {m.email}
                    </Text>
                    <Badge variant="light" color="gray">
                      {m.role} → {m.mapped_role}
                    </Badge>
                    <TextInput size="xs" placeholder="Workbench username" value={map[m.email] ?? ''} onChange={(e) => setMap((x) => ({...x, [m.email]: e.currentTarget.value}))} />
                  </Group>
                ))}
              </>
            )}
            <Group justify="flex-end">
              <Button loading={run.isPending} onClick={() => run.mutate(undefined)}>
                Import {preview.cases} use cases
              </Button>
            </Group>
          </Stack>
        )}
      </Paper>
      <Paper withBorder p="md">
        <Title order={5}>Backup</Title>
        <Text size="sm" c="dimmed">
          Download a consistent copy of the whole database. Keep it somewhere safe; it can be restored by replacing the data file.
        </Text>
        <Button mt="xs" variant="default" disabled={!can.manager} onClick={() => download('/api/settings/backup', {filename: `tracker-backup-${new Date().toISOString().slice(0, 10)}.db`}).catch((e) => notifyError(e, 'Backup failed'))}>
          Download backup
        </Button>
      </Paper>
      <Paper withBorder p="md">
        <Title order={5}>Demo data</Title>
        <Text size="sm" c="dimmed">
          Loads sample use cases, team, effort and reports so you can explore. Only possible while the workspace is empty. If you have not changed the pack, you can remove it here without clearing lifecycle, roles or custom fields.
        </Text>
        <Switch mt="xs" label="Workspace is empty" checked={state ? !state.has_data : false} readOnly />
        {state?.is_demo && (
          <Switch mt="xs" label="Current data is the sample demo pack" checked readOnly />
        )}
        <Group mt="xs" gap="xs">
          <Button variant="default" disabled={!can.manager || !!state?.has_data} loading={demo.isPending} onClick={() => demo.mutate(undefined)}>
            Load demo data
          </Button>
          <Button
            color="red"
            variant="light"
            disabled={!can.manager || !state?.is_demo}
            loading={clearDemo.isPending}
            onClick={() => {
              if (window.confirm('Remove all demo use cases, team, effort, reports and history? Lifecycle, roles and custom fields stay. You can load demo data again afterwards.')) {
                clearDemo.mutate(undefined);
              }
            }}
          >
            Clear demo data
          </Button>
        </Group>
      </Paper>
      <Paper withBorder p="md">
        <Title order={5} c="red">
          Clear workspace
        </Title>
        <Text size="sm" c="dimmed">
          Permanently removes every use case, team member, effort entry, action, dependency, report, report template, saved view and the audit history. Lifecycle stages, thresholds, roles, the reference architecture and custom field definitions are kept. Download a backup first if you need anything.
        </Text>
        <Button mt="xs" color="red" variant="light" disabled={!can.manager || !state?.has_data} onClick={() => setClearOpen(true)}>
          Clear workspace…
        </Button>
        <Modal opened={clearOpen} onClose={() => { setClearOpen(false); setConfirmText(''); }} title="Clear the whole workspace?">
          <Stack>
            <Text size="sm">This cannot be undone. Type CLEAR to confirm.</Text>
            <TextInput label="Confirmation" value={confirmText} onChange={(e) => setConfirmText(e.currentTarget.value)} autoComplete="off" />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => { setClearOpen(false); setConfirmText(''); }}>
                Cancel
              </Button>
              <Button color="red" disabled={confirmText !== 'CLEAR'} loading={clear.isPending} onClick={() => clear.mutate(undefined)}>
                Clear everything
              </Button>
            </Group>
          </Stack>
        </Modal>
      </Paper>
    </Stack>
  );
}
