import {ActionIcon, Badge, Button, Checkbox, Group, Menu, Modal, Paper, SegmentedControl, Select, Stack, Text, TextInput} from '@mantine/core';
import {IconColumns, IconDeviceFloppy, IconDownload, IconFileImport, IconPlus, IconTrash} from '@tabler/icons-react';
import {useQuery, useQueryClient} from '@tanstack/react-query';
import type {CellValueChangedEvent, ColDef, GridApi, GridReadyEvent, ICellRendererParams} from 'ag-grid-community';
import {AgGridReact} from 'ag-grid-react';
import {useEffect, useMemo, useRef, useState} from 'react';
import {Link, useNavigate, useSearchParams} from 'react-router-dom';
import {del, download, get, patch, post} from '../api';
import {ImportWizard} from '../components/ImportWizard';
import {NewUseCaseDialog} from '../components/NewUseCaseDialog';
import {PortfolioBoard} from '../components/PortfolioBoard';
import {PortfolioTimeline} from '../components/PortfolioTimeline';
import {EmptyState, ErrorBox, HealthBadge, Loading, PageHeader, PersonSelect, PriorityBadge, StateBadge} from '../components/ui';
import {notifyError, notifyOk, useAction, useCan, usePortfolio} from '../lib/hooks';
import type {PortfolioRow, SavedView} from '../types';

type Tab = 'grid' | 'board' | 'timeline';
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

interface Filters {
  q: string;
  stage: string;
  health: string;
  owner: string;
  state: string;
}
const NO_FILTERS: Filters = {q: '', stage: '', health: '', owner: '', state: 'open'};

const BASE_COLUMNS: {id: string; label: string; exportKeys: string[]}[] = [
  {id: 'name', label: 'Name', exportKeys: ['name']},
  {id: 'stage', label: 'Stage', exportKeys: ['stage']},
  {id: 'state', label: 'State', exportKeys: ['state']},
  {id: 'priority', label: 'Priority', exportKeys: ['priority']},
  {id: 'health', label: 'Health', exportKeys: ['health']},
  {id: 'owner_name', label: 'Delivery lead', exportKeys: ['owner_name']},
  {id: 'sponsor', label: 'Sponsor', exportKeys: ['sponsor']},
  {id: 'target_date', label: 'Target date', exportKeys: ['target_date']},
  {id: 'next_milestone', label: 'Next milestone', exportKeys: ['next_milestone']},
  {id: 'days_in_stage', label: 'Days in stage', exportKeys: ['days_in_stage']},
  {id: 'progress', label: 'Checklist', exportKeys: ['progress_done', 'progress_total']},
];
const DEFAULT_HIDDEN = ['sponsor', 'state'];

export function PortfolioPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const can = useCan();
  const portfolio = usePortfolio();
  const views = useQuery({queryKey: ['views'], queryFn: () => get<SavedView[]>('/api/views')});
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState<Tab>('grid');
  const [filters, setFilters] = useState<Filters>(() => {
    const health = params.get('health') ?? '';
    return {...NO_FILTERS, stage: params.get('stage') ?? '', health};
  });
  const [hidden, setHidden] = useState<string[]>(DEFAULT_HIDDEN);
  const [selected, setSelected] = useState<string[]>([]);
  const [showNew, setShowNew] = useState(params.get('new') === '1');
  const [showImport, setShowImport] = useState(false);
  const [showBulk, setShowBulk] = useState(false);
  const bulkDelete = useAction((ids: string[]) => post(`/api/use-cases/bulk-delete`, {ids}), {ok: (r) => `Deleted ${(r as {deleted: number}).deleted} use cases`, onDone: () => api.current?.deselectAll()});
  const [saveName, setSaveName] = useState<string | null>(null);
  const api = useRef<GridApi<PortfolioRow> | null>(null);

  useEffect(() => {
    if (params.get('new') === '1') {
      setShowNew(true);
      const next = new URLSearchParams(params);
      next.delete('new');
      setParams(next, {replace: true});
    }
  }, [params, setParams]);

  const data = portfolio.data;
  const rows = useMemo(() => {
    const q = filters.q.trim().toLowerCase();
    return (data?.rows ?? []).filter((r) => {
      if (filters.state === 'open' ? r.state === 'Rejected' : filters.state && r.state !== filters.state) return false;
      if (filters.stage && r.stage !== filters.stage) return false;
      if (filters.health === 'risk' ? r.health === 'On track' : filters.health && r.health !== filters.health) return false;
      if (filters.owner && r.owner_id !== filters.owner) return false;
      if (q && ![r.name, r.summary, r.sponsor, r.next_milestone, r.owner_name].some((v) => (v ?? '').toLowerCase().includes(q))) return false;
      return true;
    });
  }, [data, filters]);

  const people = data?.people ?? [];
  const customFields = data?.custom_fields ?? [];
  const allColumns = useMemo(() => [...BASE_COLUMNS.map((c) => ({id: c.id, label: c.label})), ...customFields.map((c) => ({id: `cf.${c.key}`, label: c.label}))], [customFields]);

  const columnDefs = useMemo<ColDef<PortfolioRow>[]>(() => {
    const editable = can.contributor;
    const defs: ColDef<PortfolioRow>[] = [
      {
        colId: 'name',
        field: 'name',
        headerName: 'Name',
        minWidth: 260,
        flex: 2,
        editable,
        pinned: 'left',
        checkboxSelection: true,
        headerCheckboxSelection: true,
        cellRenderer: (p: ICellRendererParams<PortfolioRow>) =>
          p.data ? (
            <Link to={`/use-cases/${p.data.id}`} style={{fontWeight: 600, color: 'inherit'}}>
              {p.value}
            </Link>
          ) : null,
      },
      {colId: 'stage', field: 'stage', headerName: 'Stage', width: 130, cellRenderer: (p: ICellRendererParams<PortfolioRow>) => <Badge variant="light">{p.value}</Badge>},
      {colId: 'state', field: 'state', headerName: 'State', width: 110, cellRenderer: (p: ICellRendererParams<PortfolioRow>) => (p.data ? <StateBadge state={p.data.state} /> : null)},
      {colId: 'priority', field: 'priority', headerName: 'Priority', width: 120, editable, cellEditor: 'agSelectCellEditor', cellEditorParams: {values: ['High', 'Medium', 'Low']}, cellRenderer: (p: ICellRendererParams<PortfolioRow>) => <PriorityBadge priority={p.value} />},
      {
        colId: 'health',
        field: 'health',
        headerName: 'Health',
        width: 140,
        editable,
        cellEditor: 'agSelectCellEditor',
        cellEditorParams: {values: ['On track', 'At risk', 'Blocked']},
        cellRenderer: (p: ICellRendererParams<PortfolioRow>) =>
          p.data ? (
            <Group gap={4} wrap="nowrap" h="100%">
              <HealthBadge health={p.data.health} hint={p.data.health_suggested !== p.data.health ? `Suggested: ${p.data.health_suggested}. ${p.data.health_reasons.join(' ')}` : undefined} />
              {p.data.health_suggested !== p.data.health && <Text span c="orange" title={`Suggested: ${p.data.health_suggested}`}>•</Text>}
            </Group>
          ) : null,
      },
      {
        colId: 'owner_name',
        field: 'owner_name',
        headerName: 'Delivery lead',
        width: 160,
        editable,
        cellEditor: 'agSelectCellEditor',
        cellEditorParams: {values: ['', ...people.map((p) => p.name)]},
        valueSetter: (p) => {
          const person = people.find((x) => x.name === p.newValue);
          p.data.owner_id = person?.id ?? null;
          p.data.owner_name = person?.name ?? '';
          return true;
        },
      },
      {colId: 'sponsor', field: 'sponsor', headerName: 'Sponsor', width: 150, editable},
      {
        colId: 'target_date',
        field: 'target_date',
        headerName: 'Target date',
        width: 130,
        editable,
        valueFormatter: (p) => p.value ?? '',
        valueParser: (p) => {
          const v = String(p.newValue ?? '').trim();
          return v === '' ? null : DATE_RE.test(v) ? v : p.oldValue;
        },
      },
      {colId: 'next_milestone', field: 'next_milestone', headerName: 'Next milestone', minWidth: 200, flex: 1, editable},
      {
        colId: 'days_in_stage',
        field: 'days_in_stage',
        headerName: 'In stage',
        width: 120,
        cellRenderer: (p: ICellRendererParams<PortfolioRow>) =>
          p.data ? (
            <Text span size="sm" c={p.data.sla_breached ? 'red' : undefined} fw={p.data.sla_breached ? 700 : undefined}>
              {p.data.days_in_stage}d{p.data.sla_days ? ` / ${p.data.sla_days}d` : ''}
            </Text>
          ) : null,
      },
      {colId: 'progress', headerName: 'Checklist', width: 110, valueGetter: (p) => (p.data ? `${p.data.progress_done}/${p.data.progress_total}` : '')},
      ...customFields.map<ColDef<PortfolioRow>>((c) => ({
        colId: `cf.${c.key}`,
        headerName: c.label,
        width: 150,
        editable,
        valueGetter: (p) => p.data?.custom_fields?.[c.key] ?? '',
        valueSetter: (p) => {
          p.data.custom_fields = {...p.data.custom_fields, [c.key]: String(p.newValue ?? '')};
          return true;
        },
      })),
    ];
    return defs.map((d) => ({...d, hide: hidden.includes(d.colId as string)}));
  }, [can.contributor, people, customFields, hidden]);

  const onCellValueChanged = async (e: CellValueChangedEvent<PortfolioRow>) => {
    if (!e.data || e.newValue === e.oldValue) return;
    const colId = e.column.getColId();
    let fields: Record<string, unknown>;
    if (colId === 'owner_name') fields = {owner_id: e.data.owner_id};
    else if (colId.startsWith('cf.')) fields = {[colId]: e.newValue};
    else fields = {[colId]: e.newValue};
    try {
      await patch(`/api/use-cases/${e.data.id}`, {version: e.data.version, fields});
      notifyOk('Saved');
    } catch (err) {
      notifyError(err);
    }
    void qc.invalidateQueries({queryKey: ['portfolio']});
  };

  const exportView = useAction(
    () => {
      const keys = BASE_COLUMNS.filter((c) => !hidden.includes(c.id)).flatMap((c) => c.exportKeys);
      const cf = customFields.filter((c) => !hidden.includes(`cf.${c.key}`)).map((c) => `cf.${c.key}`);
      return download('/api/export/excel', {method: 'POST', json: {ids: rows.map((r) => r.id), columns: [...keys, ...cf]}, filename: 'portfolio.xlsx'});
    },
    {silent: false},
  );

  const saveView = useAction((name: string) => post('/api/views', {name, config: {filters, hidden, tab}}), {ok: 'View saved', onDone: () => setSaveName(null)});
  const removeView = useAction((id: string) => del(`/api/views/${id}`), {ok: 'View deleted'});
  const applyView = (id: string | null) => {
    const v = views.data?.find((x) => x.id === id);
    if (!v) return;
    const cfg = v.config as {filters?: Filters; hidden?: string[]; tab?: Tab};
    setFilters({...NO_FILTERS, ...(cfg.filters ?? {})});
    if (cfg.hidden) setHidden(cfg.hidden);
    if (cfg.tab) setTab(cfg.tab);
  };
  const [viewId, setViewId] = useState<string | null>(null);

  if (portfolio.isLoading) return <Loading />;
  if (portfolio.error || !data) return <ErrorBox error={portfolio.error} />;
  const filtered = JSON.stringify(filters) !== JSON.stringify(NO_FILTERS);

  return (
    <Stack>
      <PageHeader
        title="Portfolio"
        subtitle={`${rows.length} of ${data.rows.length} use cases`}
        actions={
          <>
            <Button variant="default" leftSection={<IconFileImport size={16} />} disabled={!can.manager} onClick={() => setShowImport(true)}>
              Import
            </Button>
            <Button variant="default" leftSection={<IconDownload size={16} />} loading={exportView.isPending} onClick={() => exportView.mutate(undefined)}>
              Export Excel
            </Button>
            <Button leftSection={<IconPlus size={16} />} disabled={!can.contributor} onClick={() => setShowNew(true)}>
              New use case
            </Button>
          </>
        }
      />
      <Paper withBorder p="sm">
        <Group gap="sm" align="flex-end">
          <TextInput label="Search" placeholder="Name, sponsor, milestone" value={filters.q} onChange={(e) => setFilters((f) => ({...f, q: e.currentTarget.value}))} w={220} />
          <Select label="Stage" clearable placeholder="All" data={data.stages} value={filters.stage || null} onChange={(v) => setFilters((f) => ({...f, stage: v ?? ''}))} w={150} />
          <Select
            label="Health"
            clearable
            placeholder="All"
            data={[{value: 'risk', label: 'At risk or blocked'}, 'On track', 'At risk', 'Blocked']}
            value={filters.health || null}
            onChange={(v) => setFilters((f) => ({...f, health: v ?? ''}))}
            w={170}
          />
          <PersonSelect people={people} label="Delivery lead" placeholder="Anyone" value={filters.owner || null} onChange={(v) => setFilters((f) => ({...f, owner: v ?? ''}))} w={170} />
          <Select
            label="Show"
            allowDeselect={false}
            data={[{value: 'open', label: 'Active and on hold'}, {value: 'Active', label: 'Active'}, {value: 'On hold', label: 'On hold'}, {value: 'Rejected', label: 'Rejected'}, {value: '', label: 'Everything'}]}
            value={filters.state}
            onChange={(v) => setFilters((f) => ({...f, state: v ?? ''}))}
            w={170}
          />
          {filtered && (
            <Button variant="subtle" onClick={() => setFilters(NO_FILTERS)}>
              Clear filters
            </Button>
          )}
          <Group gap={6} ml="auto" align="flex-end">
            <Select placeholder="Saved views" data={(views.data ?? []).map((v) => ({value: v.id, label: v.name}))} value={viewId} onChange={(v) => { setViewId(v); applyView(v); }} clearable w={170} />
            {viewId && can.contributor && (
              <ActionIcon variant="subtle" color="red" aria-label="Delete view" onClick={() => { removeView.mutate(viewId); setViewId(null); }}>
                <IconTrash size={16} />
              </ActionIcon>
            )}
            <Button variant="default" leftSection={<IconDeviceFloppy size={16} />} disabled={!can.contributor} onClick={() => setSaveName('')}>
              Save view
            </Button>
          </Group>
        </Group>
      </Paper>
      <Group justify="space-between">
        <SegmentedControl value={tab} onChange={(v) => setTab(v as Tab)} data={[{value: 'grid', label: 'Grid'}, {value: 'board', label: 'Board'}, {value: 'timeline', label: 'Timeline'}]} />
        {tab === 'grid' && (
          <Menu closeOnItemClick={false}>
            <Menu.Target>
              <Button variant="default" leftSection={<IconColumns size={16} />}>
                Columns
              </Button>
            </Menu.Target>
            <Menu.Dropdown>
              {allColumns.map((c) => (
                <Menu.Item key={c.id} component="div">
                  <Checkbox label={c.label} checked={!hidden.includes(c.id)} disabled={c.id === 'name'} onChange={(e) => setHidden((h) => (e.currentTarget.checked ? h.filter((x) => x !== c.id) : [...h, c.id]))} />
                </Menu.Item>
              ))}
            </Menu.Dropdown>
          </Menu>
        )}
      </Group>

      {tab === 'grid' && (
        <>
          {selected.length > 0 && (
            <Paper withBorder p="xs" bg="var(--mantine-color-lakehouse-0)">
              <Group justify="space-between">
                <Text size="sm" fw={600}>
                  {selected.length} selected
                </Text>
                <Group gap="xs">
                  <Button size="compact-md" disabled={!can.contributor} onClick={() => setShowBulk(true)}>
                    Edit selected
                  </Button>
                  <Button size="compact-md" color="red" variant="light" disabled={!can.manager} loading={bulkDelete.isPending} leftSection={<IconTrash size={14} />} onClick={() => { if (window.confirm(`Delete ${selected.length} use case${selected.length === 1 ? '' : 's'}? This cannot be undone.`)) bulkDelete.mutate(selected); }}>
                    Delete selected
                  </Button>
                  <Button size="compact-md" variant="default" onClick={() => api.current?.deselectAll()}>
                    Clear selection
                  </Button>
                </Group>
              </Group>
            </Paper>
          )}
          {rows.length === 0 ? (
            <EmptyState title="No use cases match">Change the filters, or add a use case.</EmptyState>
          ) : (
            <div className="ag-theme-quartz" style={{height: 'calc(100vh - 330px)', minHeight: 360, width: '100%'}}>
              <AgGridReact<PortfolioRow>
                rowData={rows}
                columnDefs={columnDefs}
                getRowId={(p) => p.data.id}
                rowSelection="multiple"
                suppressRowClickSelection
                singleClickEdit
                stopEditingWhenCellsLoseFocus
                onGridReady={(e: GridReadyEvent<PortfolioRow>) => { api.current = e.api; }}
                onSelectionChanged={(e) => setSelected(e.api.getSelectedRows().map((r) => r.id))}
                onCellValueChanged={(e) => void onCellValueChanged(e)}
                defaultColDef={{sortable: true, resizable: true, filter: true}}
                onRowDoubleClicked={(e) => e.data && navigate(`/use-cases/${e.data.id}`)}
              />
            </div>
          )}
          <Text size="xs" c="dimmed">
            Click a cell to edit it. Changes save immediately and are recorded in the audit trail. Double-click a row to open it.
          </Text>
        </>
      )}
      {tab === 'board' && <PortfolioBoard rows={rows} stages={data.stages} canMove={can.manager} />}
      {tab === 'timeline' && <PortfolioTimeline rows={rows} />}

      <NewUseCaseDialog opened={showNew} onClose={() => setShowNew(false)} />
      <ImportWizard opened={showImport} onClose={() => setShowImport(false)} />
      <BulkDialog opened={showBulk} ids={selected} people={people} onClose={() => setShowBulk(false)} onDone={() => api.current?.deselectAll()} />
      <Modal opened={saveName !== null} onClose={() => setSaveName(null)} title="Save this view">
        <Stack>
          <Text size="sm" c="dimmed">
            Saves the current filters, columns and tab so you can come back to them.
          </Text>
          <TextInput label="Name" value={saveName ?? ''} onChange={(e) => setSaveName(e.currentTarget.value)} data-autofocus />
          <Group justify="flex-end">
            <Button disabled={!saveName?.trim()} loading={saveView.isPending} onClick={() => saveView.mutate(saveName!.trim())}>
              Save
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}

function BulkDialog({opened, ids, people, onClose, onDone}: {opened: boolean; ids: string[]; people: {id: string; name: string}[]; onClose: () => void; onDone: () => void}) {
  const [priority, setPriority] = useState<string | null>(null);
  const [health, setHealth] = useState<string | null>(null);
  const [owner, setOwner] = useState<string | null>(null);
  const [sponsor, setSponsor] = useState('');
  const [target, setTarget] = useState('');
  const fields: Record<string, unknown> = {};
  if (priority) fields.priority = priority;
  if (health) fields.health = health;
  if (owner) fields.owner_id = owner;
  if (sponsor.trim()) fields.sponsor = sponsor.trim();
  if (target) fields.target_date = target;
  const run = useAction(() => post('/api/use-cases/bulk', {ids, fields}), {
    ok: `Updated ${ids.length} use cases`,
    onDone: () => {
      setPriority(null);
      setHealth(null);
      setOwner(null);
      setSponsor('');
      setTarget('');
      onDone();
      onClose();
    },
  });
  return (
    <Modal opened={opened} onClose={onClose} title={`Edit ${ids.length} use cases`}>
      <Stack>
        <Text size="sm" c="dimmed">
          Only the fields you fill in are changed. All changes are applied together or not at all.
        </Text>
        <Group grow>
          <Select label="Priority" clearable data={['High', 'Medium', 'Low']} value={priority} onChange={setPriority} />
          <Select label="Health" clearable data={['On track', 'At risk', 'Blocked']} value={health} onChange={setHealth} />
        </Group>
        <PersonSelect people={people} label="Delivery lead" value={owner} onChange={setOwner} />
        <TextInput label="Sponsor" value={sponsor} onChange={(e) => setSponsor(e.currentTarget.value)} />
        <TextInput label="Target date" type="date" value={target} onChange={(e) => setTarget(e.currentTarget.value)} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={Object.keys(fields).length === 0} loading={run.isPending} onClick={() => run.mutate(undefined)}>
            Apply to {ids.length}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
