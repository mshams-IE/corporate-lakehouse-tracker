import {Alert, Badge, Button, FileButton, Group, Menu, Modal, Paper, ScrollArea, SegmentedControl, Select, SimpleGrid, Stack, Switch, Tabs, Text, Textarea, TextInput, Title} from '@mantine/core';
import {IconChevronDown, IconDownload, IconPlus, IconTrash, IconUpload} from '@tabler/icons-react';
import {useQuery} from '@tanstack/react-query';
import {useEffect, useState} from 'react';
import {Link, useSearchParams} from 'react-router-dom';
import {del, download, get, post, put, upload} from '../api';
import {TemplateFillDialog} from '../components/TemplateFillDialog';
import {EmptyState, ErrorBox, Loading, ModeTag, PageHeader, CitedText} from '../components/ui';
import {ago, fmtDate, isoToday} from '../lib/format';
import {notifyError, useAction, useCan, useNames, usePortfolio} from '../lib/hooks';
import type {Report, ReportSummary, ReportTemplate, SteercoDelta} from '../types';

export function ReportsPage() {
  const can = useCan();
  const list = useQuery({queryKey: ['reports'], queryFn: () => get<ReportSummary[]>('/api/reports')});
  const delta = useQuery({queryKey: ['reports-delta'], queryFn: () => get<SteercoDelta>('/api/reports/delta')});
  const info = useQuery({queryKey: ['digest-info'], queryFn: () => get<{path: string; files: {name: string; size: number; modified: string}[]}>('/api/digest/info')});
  const [params, setParams] = useSearchParams();
  const [selected, setSelected] = useState<string | null>(params.get('report'));
  const [drafting, setDrafting] = useState(false);
  const {cases} = useNames();

  useEffect(() => {
    if (params.get('report')) setParams({}, {replace: true});
  }, [params, setParams]);

  useEffect(() => {
    if (!selected && list.data?.length) setSelected(list.data[0].id);
  }, [list.data, selected]);

  if (list.isLoading) return <Loading />;
  if (list.error || !list.data) return <ErrorBox error={list.error} />;

  return (
    <Stack>
      <PageHeader
        title="Reports"
        subtitle="Weekly status and SteerCo packs drafted from live data. Review, edit, then export."
        actions={
          <>
            <Button variant="default" onClick={() => window.open('/api/digest', '_blank', 'noopener')}>
              Preview digest
            </Button>
            <Button leftSection={<IconPlus size={16} />} disabled={!can.contributor} onClick={() => setDrafting(true)}>
              New report
            </Button>
          </>
        }
      />
      <Group align="flex-start" wrap="nowrap" gap="md">
        <Stack w={290} style={{flexShrink: 0}} gap="xs">
          {list.data.length === 0 && <EmptyState title="No reports yet">Draft your first weekly status.</EmptyState>}
          {list.data.map((r) => (
            <Paper key={r.id} withBorder p="sm" style={{cursor: 'pointer', borderColor: r.id === selected ? 'var(--mantine-color-lakehouse-6)' : undefined}} onClick={() => setSelected(r.id)} data-testid="report-item">
              <Text size="sm" fw={600}>
                {r.name}
              </Text>
              <Group gap={6} mt={4}>
                <Badge size="sm" variant="light" color={r.status === 'SteerCo' ? 'teal' : r.status === 'Reviewed' ? 'blue' : 'gray'}>
                  {r.status}
                </Badge>
                <Text size="xs" c="dimmed">
                  {r.kind === 'steerco' ? 'SteerCo' : 'Weekly'} · {ago(r.created_at)}
                </Text>
              </Group>
              <Badge size="xs" mt={4} variant="outline" color={r.scope === 'use_case' ? 'blue' : 'gray'} data-testid="scope-badge">
                {r.scope === 'use_case' ? `Use case: ${(r.use_case_id && cases.get(r.use_case_id)) || 'removed'}` : 'Whole portfolio'}
              </Badge>
            </Paper>
          ))}
          <TemplateLibrary />
          <Paper withBorder p="sm">
            <Text size="sm" fw={600}>
              Email digest
            </Text>
            <Text size="xs" c="dimmed">
              The scheduled job writes files to {info.data?.path ?? 'data/reports/outbox/latest/'} for your mail tool to pick up.
            </Text>
            {info.data?.files.map((f) => (
              <Text key={f.name} size="xs">
                {f.name} · {ago(f.modified)}
              </Text>
            ))}
            {info.data && info.data.files.length === 0 && (
              <Text size="xs" c="dimmed">
                Nothing generated yet.
              </Text>
            )}
          </Paper>
        </Stack>
        <div style={{flex: 1, minWidth: 0}}>
          {selected ? <ReportEditor key={selected} id={selected} delta={delta.data} onDeleted={() => setSelected(null)} /> : <EmptyState title="Select a report" />}
        </div>
      </Group>
      <DraftDialog opened={drafting} onClose={() => setDrafting(false)} onCreated={(id) => setSelected(id)} />
    </Stack>
  );
}

function DraftDialog({opened, onClose, onCreated}: {opened: boolean; onClose: () => void; onCreated: (id: string) => void}) {
  const [kind, setKind] = useState('weekly');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState(isoToday());
  const [useAi, setUseAi] = useState(true);
  const [note, setNote] = useState('');
  const [scope, setScope] = useState('portfolio');
  const [caseId, setCaseId] = useState<string | null>(null);
  const portfolio = usePortfolio();
  const draft = useAction(() => post<Report>('/api/reports/draft', {kind, start: start || null, end: end || null, use_ai: useAi, use_case_id: scope === 'use_case' ? caseId : null}), {
    ok: 'Draft ready',
    onDone: (r) => {
      onCreated(r.id);
      setNote(r.note ?? '');
      if (!r.note) onClose();
    },
  });
  return (
    <Modal opened={opened} onClose={() => { setNote(''); onClose(); }} title="New report">
      <Stack>
        <Select label="Type" data={[{value: 'weekly', label: 'Weekly status'}, {value: 'steerco', label: 'SteerCo pack'}]} value={kind} onChange={(v) => setKind(v ?? 'weekly')} allowDeselect={false} />
        <div>
          <Text size="sm" fw={500} mb={4}>
            Covers
          </Text>
          <SegmentedControl fullWidth value={scope} onChange={setScope} data={[{value: 'portfolio', label: 'Whole portfolio'}, {value: 'use_case', label: 'One use case'}]} aria-label="Report scope" />
        </div>
        {scope === 'use_case' && (
          <Select
            label="Use case"
            searchable
            placeholder="Choose a use case"
            data={(portfolio.data?.rows ?? []).filter((r) => r.state !== 'Rejected').map((r) => ({value: r.id, label: r.name}))}
            value={caseId}
            onChange={setCaseId}
          />
        )}
        <Group grow>
          <TextInput type="date" label="From" description="Blank for the default period" value={start} onChange={(e) => setStart(e.currentTarget.value)} />
          <TextInput type="date" label="To" value={end} onChange={(e) => setEnd(e.currentTarget.value)} />
        </Group>
        <Switch label="Write the narrative with the model" description="Every statement is checked against your records and cites its source." checked={useAi} onChange={(e) => setUseAi(e.currentTarget.checked)} />
        {note && (
          <Alert color="yellow">
            {note}
            <Group justify="flex-end" mt="xs">
              <Button size="compact-sm" onClick={() => { setNote(''); onClose(); }}>
                Close
              </Button>
            </Group>
          </Alert>
        )}
        <Group justify="flex-end">
          <Button loading={draft.isPending} disabled={scope === 'use_case' && !caseId} onClick={() => draft.mutate(undefined)}>
            Draft report
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function ReportEditor({id, delta, onDeleted}: {id: string; delta?: SteercoDelta; onDeleted: () => void}) {
  const can = useCan();
  const query = useQuery({queryKey: ['report', id], queryFn: () => get<Report>(`/api/reports/${id}`)});
  const [name, setName] = useState('');
  const [body, setBody] = useState('');
  const [status, setStatus] = useState('Draft');
  const [loadedVersion, setLoadedVersion] = useState(-1);
  const r = query.data;
  useEffect(() => {
    if (r && r.version !== loadedVersion) {
      setName(r.name);
      setBody(r.body);
      setStatus(r.status);
      setLoadedVersion(r.version);
    }
  }, [r, loadedVersion]);

  const save = useAction(() => put<Report>(`/api/reports/${id}`, {name, body, status, expected_version: r!.version}), {ok: 'Report saved'});
  const remove = useAction(() => del(`/api/reports/${id}`), {ok: 'Report deleted', onDone: onDeleted});
  const [filling, setFilling] = useState(false);
  const exportAs = (fmt: string, detail = 'summary') =>
    download(`/api/reports/${id}/export/${fmt}?detail=${detail}`, {filename: `${name || 'report'}${detail === 'full' ? '-full' : ''}.${fmt}`}).catch((e) => notifyError(e, 'Export failed'));

  if (query.isLoading) return <Loading />;
  if (query.error || !r) return <ErrorBox error={query.error} />;
  const dirty = name !== r.name || body !== r.body || status !== r.status;
  const showDelta = r.kind === 'steerco' && delta?.baseline;

  return (
    <Stack>
      <Group justify="space-between" align="flex-end">
        <TextInput label="Name" value={name} onChange={(e) => setName(e.currentTarget.value)} style={{flex: 1}} disabled={!can.contributor} />
        <Select
          label="Status"
          w={200}
          allowDeselect={false}
          data={[{value: 'Draft', label: 'Draft'}, {value: 'Reviewed', label: 'Reviewed'}, {value: 'SteerCo', label: 'SteerCo baseline', disabled: !can.manager}]}
          value={status}
          onChange={(v) => setStatus(v ?? 'Draft')}
          disabled={!can.contributor}
        />
        <Button disabled={!dirty || !can.contributor} loading={save.isPending} onClick={() => save.mutate(undefined)}>
          Save
        </Button>
      </Group>
      <Group gap="xs">
        <Text size="xs" c="dimmed">
          {fmtDate(r.start)} to {fmtDate(r.end)} · version {r.version}
        </Text>
        <ModeTag mode={r.mode} />
        <Badge size="sm" variant="outline" color={r.scope === 'use_case' ? 'blue' : 'gray'}>
          {r.scope === 'use_case' ? 'One use case' : 'Whole portfolio'}
        </Badge>
        {status === 'SteerCo' && <Badge color="teal">Baseline for the next SteerCo comparison</Badge>}
        <Group gap="xs" ml="auto">
          <Menu position="bottom-end">
            <Menu.Target>
              <Button size="compact-sm" variant="default" leftSection={<IconDownload size={14} />} rightSection={<IconChevronDown size={14} />}>
                Export
              </Button>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item onClick={() => void exportAs('pptx')}>PowerPoint</Menu.Item>
              <Menu.Item onClick={() => void exportAs('xlsx')}>Excel</Menu.Item>
              <Menu.Item onClick={() => void exportAs('html')}>HTML</Menu.Item>
              {r.scope === 'portfolio' && (
                <>
                  <Menu.Divider />
                  <Menu.Label>Full pack: summary plus every use case</Menu.Label>
                  <Menu.Item onClick={() => void exportAs('pptx', 'full')}>Full pack, PowerPoint</Menu.Item>
                  <Menu.Item onClick={() => void exportAs('xlsx', 'full')}>Full pack, Excel</Menu.Item>
                </>
              )}
              <Menu.Divider />
              <Menu.Item disabled={!can.contributor} onClick={() => setFilling(true)}>
                Using a template…
              </Menu.Item>
            </Menu.Dropdown>
          </Menu>
          {can.manager && (
            <Button size="compact-sm" color="red" variant="subtle" loading={remove.isPending} onClick={() => remove.mutate(undefined)}>
              Delete
            </Button>
          )}
        </Group>
      </Group>
      <Tabs defaultValue="read">
        <Tabs.List>
          <Tabs.Tab value="read">Read</Tabs.Tab>
          <Tabs.Tab value="edit">Edit text</Tabs.Tab>
          {showDelta && <Tabs.Tab value="delta">Since last SteerCo</Tabs.Tab>}
        </Tabs.List>
        <Tabs.Panel value="read" pt="md">
          <Paper withBorder p="md">
            <Preview body={body} />
          </Paper>
        </Tabs.Panel>
        <Tabs.Panel value="edit" pt="md">
          <Text size="xs" c="dimmed" mb={4}>
            Use # for the headline, ## for section titles and one line per statement. Keep source markers such as {'{use_cases/ID}'} so statements stay linked to their records.
          </Text>
          <Textarea autosize minRows={14} maxRows={30} value={body} onChange={(e) => setBody(e.currentTarget.value)} disabled={!can.contributor} styles={{input: {fontFamily: 'ui-monospace, monospace', fontSize: 13}}} aria-label="Report text" />
        </Tabs.Panel>
        {showDelta && delta && (
          <Tabs.Panel value="delta" pt="md">
            <DeltaPanel delta={delta} />
          </Tabs.Panel>
        )}
      </Tabs>
      <TemplateFillDialog report={{id: r.id, name: r.name, scope: r.scope}} opened={filling} onClose={() => setFilling(false)} />
    </Stack>
  );
}

function TemplateLibrary() {
  const can = useCan();
  const list = useQuery({queryKey: ['report-templates'], queryFn: () => get<ReportTemplate[]>('/api/report-templates')});
  const add = useAction((file: File) => upload<ReportTemplate>('/api/report-templates', file), {ok: (t) => `Template '${t.name}' saved (${t.slot_count} places to fill)`});
  const remove = useAction((id: string) => del(`/api/report-templates/${id}`), {ok: 'Template deleted'});
  return (
    <Paper withBorder p="sm" data-testid="template-library">
      <Group justify="space-between" mb={4}>
        <Text size="sm" fw={600}>
          Template library
        </Text>
        {can.manager && (
          <FileButton accept=".pptx,.xlsx" onChange={(f) => f && add.mutate(f)}>
            {(props) => (
              <Button {...props} size="compact-xs" variant="light" leftSection={<IconUpload size={12} />} loading={add.isPending} aria-label="Upload template">
                Upload
              </Button>
            )}
          </FileButton>
        )}
      </Group>
      <Text size="xs" c="dimmed" mb={4}>
        PowerPoint or Excel files the model fills from a report. No special markup is needed; you review everything before download.
      </Text>
      {list.data?.length === 0 && (
        <Text size="xs" c="dimmed">
          {can.manager ? 'Upload your first template.' : 'No templates yet. Ask a Manager to upload one.'}
        </Text>
      )}
      {list.data?.map((t) => (
        <Group key={t.id} justify="space-between" wrap="nowrap" gap={4} data-testid="template-item">
          <div style={{minWidth: 0}}>
            <Text size="xs" fw={600} truncate>
              {t.name}
            </Text>
            <Text size="xs" c="dimmed">
              {t.kind === 'pptx' ? 'PowerPoint' : 'Excel'} · {Math.max(1, Math.round(t.size / 1024))} KB · {t.slot_count} places
            </Text>
          </div>
          {can.manager && (
            <Button size="compact-xs" variant="subtle" color="red" aria-label={`Delete template ${t.name}`} onClick={() => remove.mutate(t.id)}>
              <IconTrash size={12} />
            </Button>
          )}
        </Group>
      ))}
    </Paper>
  );
}

function Preview({body}: {body: string}) {
  const lines = body.split('\n');
  return (
    <Stack gap={4}>
      {lines.map((l, i) => {
        if (l.startsWith('# ')) return <Title key={i} order={3}>{l.slice(2)}</Title>;
        if (l.startsWith('## ')) return <Title key={i} order={5} mt="sm">{l.slice(3)}</Title>;
        if (!l.trim()) return null;
        return (
          <Text key={i} size="sm" pl="sm">
            • <CitedText text={l.replace(/^[-•]\s*/, '')} />
          </Text>
        );
      })}
    </Stack>
  );
}

function DeltaPanel({delta}: {delta: SteercoDelta}) {
  const b = delta.baseline!;
  return (
    <Stack>
      <Text size="sm" c="dimmed">
        Compared with {b.name} ({fmtDate(b.end)}).
      </Text>
      <SimpleGrid cols={{base: 1, md: 3}}>
        <Paper withBorder p="sm">
          <Text fw={600} size="sm" mb={4}>
            Stage moves ({delta.moves.length})
          </Text>
          {delta.moves.length === 0 && <Text size="sm" c="dimmed">None</Text>}
          {delta.moves.map((m) => (
            <Text key={m.id} size="sm">
              <Link to={`/use-cases/${m.id}`}>{m.name}</Link>: {m.from} → {m.to}
            </Text>
          ))}
        </Paper>
        <Paper withBorder p="sm">
          <Text fw={600} size="sm" mb={4}>
            Health changes ({delta.health_changes.length})
          </Text>
          {delta.health_changes.length === 0 && <Text size="sm" c="dimmed">None</Text>}
          {delta.health_changes.map((m) => (
            <Text key={m.id} size="sm">
              <Link to={`/use-cases/${m.id}`}>{m.name}</Link>: {m.from} → {m.to}
            </Text>
          ))}
        </Paper>
        <Paper withBorder p="sm">
          <Text fw={600} size="sm" mb={4}>
            New use cases ({delta.new_cases.length})
          </Text>
          {delta.new_cases.length === 0 && <Text size="sm" c="dimmed">None</Text>}
          {delta.new_cases.map((m) => (
            <Text key={m.id} size="sm">
              <Link to={`/use-cases/${m.id}`}>{m.name}</Link> ({m.stage})
            </Text>
          ))}
        </Paper>
      </SimpleGrid>
      <Paper withBorder p="sm">
        <Text fw={600} size="sm" mb={4}>
          Changes recorded since then
        </Text>
        <ScrollArea.Autosize mah={260}>
          {delta.audit.map((a) => (
            <Text key={a.id} size="sm">
              <Text span c="dimmed">
                {ago(a.at)} · {a.who}:{' '}
              </Text>
              {a.what}
            </Text>
          ))}
        </ScrollArea.Autosize>
      </Paper>
    </Stack>
  );
}
