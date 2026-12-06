import {Alert, Anchor, Badge, Box, Button, Checkbox, Group, Menu, Modal, NumberInput, Paper, SegmentedControl, Select, SimpleGrid, Stack, Tabs, Text, Textarea, TextInput, Title, UnstyledButton} from '@mantine/core';
import {IconArrowRight, IconCheck, IconChevronDown, IconPencil, IconFileText, IconPlayerPause, IconPlayerPlay, IconSend, IconTrash, IconX} from '@tabler/icons-react';
import {useQuery} from '@tanstack/react-query';
import {lazy, Suspense, useEffect, useMemo, useState} from 'react';
import {Link, useNavigate, useParams, useSearchParams} from 'react-router-dom';
import {del, get, patch, post} from '../api';
import {useGateFlow} from '../components/GateDialog';
import {EmptyState, ErrorBox, HealthBadge, Loading, ModeTag, PersonSelect, PriorityBadge, StateBadge} from '../components/ui';
import {ago, describeValue, fmtDate, fmtDateTime, pct, shortWeek} from '../lib/format';
import {useAction, useCan, usePortfolio} from '../lib/hooks';
import {HealthChip, PersonAvatar, Ring} from '../components/Revamp';
import {CasePath} from '../components/CasePath';
import {LiveChip} from '../live/LiveBits';
import {LiveTab} from '../live/LiveTab';
import {useLiveEnabled} from '../live/live';
import type {ActionItem, ChecklistItem, Dependency, EffortEntry, Health, Person, UseCaseDetail} from '../types';

const ArchitectureEditor = lazy(() => import('../components/ArchitectureEditor'));

const PRIORITIES = ['High', 'Medium', 'Low'];
const HEALTHS: Health[] = ['On track', 'At risk', 'Blocked'];
const ACTION_STATES = ['Not started', 'In progress', 'Blocked', 'Done', 'Not applicable'];
const DEP_STATUSES = ['Open', 'In progress', 'Blocked', 'Closed'];

type Form = Record<string, string>;
const FIELD_KEYS = ['name', 'summary', 'priority', 'health', 'owner_id', 'sponsor', 'target_date', 'date_type', 'next_milestone', 'requested', 'offered', 'agreed', 'conditions'] as const;

function toForm(uc: UseCaseDetail['use_case']): Form {
  const f: Form = {};
  FIELD_KEYS.forEach((k) => {
    f[k] = (uc[k as keyof typeof uc] as string | null) ?? '';
  });
  Object.entries(uc.custom_fields || {}).forEach(([k, v]) => {
    f[`cf.${k}`] = v ?? '';
  });
  return f;
}

export function UseCasePage() {
  const {id = ''} = useParams();
  const navigate = useNavigate();
  const can = useCan();
  const portfolio = usePortfolio();
  const {data, error, isLoading} = useQuery({queryKey: ['use-case', id], queryFn: () => get<UseCaseDetail>(`/api/use-cases/${id}`)});
  const {attempt, dialog} = useGateFlow();
  const [stateModal, setStateModal] = useState<'On hold' | 'Rejected' | null>(null);
  const [stateReason, setStateReason] = useState('');
  const [update, setUpdate] = useState<{message: string; mode: string} | null>(null);
  const [searchParams] = useSearchParams();
  const [tab, setTab] = useState<string>(searchParams.get('tab') ?? 'summary');
  const tabParam = searchParams.get('tab');
  useEffect(() => setTab(tabParam ?? 'summary'), [id, tabParam]);
  const people = portfolio.data?.people ?? [];
  const live = useLiveEnabled();

  const setState = useAction((p: {state: string; reason?: string}) => post(`/api/use-cases/${id}/state`, p), {ok: 'State updated', onDone: () => setStateModal(null)});
  const acceptHealth = useAction(() => post(`/api/use-cases/${id}/health/accept`), {ok: 'Health updated'});
  const remove = useAction(() => del(`/api/use-cases/${id}`), {ok: 'Use case deleted', onDone: () => navigate('/portfolio')});
  const caseReport = useAction(() => post<{id: string}>('/api/reports/draft', {kind: 'weekly', use_case_id: id}), {ok: 'Report drafted', onDone: (r) => navigate(`/reports?report=${r.id}`)});
  const stakeholder = useAction(() => post<{message: string; mode: string}>(`/api/use-cases/${id}/stakeholder-update`), {silent: false, onDone: (r) => setUpdate(r)});

  if (isLoading) return <Loading />;
  if (error || !data) return <ErrorBox error={error} />;
  const uc = data.use_case;
  const stageIdx = data.stages.findIndex((s) => s.name === uc.stage);
  const sla = data.sla_days;
  const slaPct = sla ? Math.min(100, Math.round((data.days_in_stage / sla) * 100)) : 0;
  const over = !!sla && data.days_in_stage > sla;
  const editable = can.contributor;

  const move = (target: string) =>
    attempt({title: `Move ${uc.name} to ${target}`, run: (reason) => post(`/api/use-cases/${id}/stage`, {stage: target, reason: reason ?? ''})});
  const advance = () =>
    data.next_stage &&
    attempt({title: `Advance ${uc.name} to ${data.next_stage}`, run: (reason) => post(`/api/use-cases/${id}/advance`, {override_reason: reason})});

  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-start" wrap="wrap">
        <Stack gap={4} style={{minWidth: 0}}>
          <Anchor component={Link} to="/portfolio" size="sm">
            ← Portfolio
          </Anchor>
          <Group gap="xs">
            <Title order={2}>{uc.name}</Title>
            <StateBadge state={uc.state} />
          </Group>
          <Group gap="xs">
            <Badge variant="light">{uc.stage}</Badge>
            <HealthBadge health={uc.health} />
            <PriorityBadge priority={uc.priority} />
            <LiveChip caseId={uc.id} />
            {uc.state !== 'Active' && uc.state_reason && (
              <Text size="sm" c="dimmed">
                {uc.state}: {uc.state_reason}
              </Text>
            )}
          </Group>
        </Stack>
        <Group gap="xs" wrap="wrap">
          <Button variant="light" color="accent" leftSection={<IconSend size={16} />} loading={stakeholder.isPending} onClick={() => stakeholder.mutate(undefined)}>
            Draft update
          </Button>
          {editable && (
            <Button variant="default" leftSection={<IconPencil size={16} />} onClick={() => setTab('overview')}>
              Edit
            </Button>
          )}
          {can.contributor && (
            <Button variant="default" leftSection={<IconFileText size={16} />} loading={caseReport.isPending} onClick={() => caseReport.mutate(undefined)}>
              Report on this use case
            </Button>
          )}
          {can.manager && uc.state === 'Active' && data.next_stage && (
            <Button rightSection={<IconArrowRight size={16} />} onClick={advance}>
              Advance to {data.next_stage}
            </Button>
          )}
          {can.manager && (
            <Menu position="bottom-end">
              <Menu.Target>
                <Button variant="default" rightSection={<IconChevronDown size={14} />}>
                  Actions
                </Button>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label>Move to stage</Menu.Label>
                {data.stages.map((s) => (
                  <Menu.Item key={s.name} disabled={s.name === uc.stage} onClick={() => move(s.name)}>
                    {s.name}
                  </Menu.Item>
                ))}
                <Menu.Divider />
                {uc.state === 'Active' ? (
                  <Menu.Item leftSection={<IconPlayerPause size={14} />} onClick={() => { setStateReason(''); setStateModal('On hold'); }}>
                    Put on hold
                  </Menu.Item>
                ) : (
                  <Menu.Item leftSection={<IconPlayerPlay size={14} />} onClick={() => setState.mutate({state: 'Active'})}>
                    Resume
                  </Menu.Item>
                )}
                {uc.state !== 'Rejected' && (
                  <Menu.Item color="red" leftSection={<IconX size={14} />} onClick={() => { setStateReason(''); setStateModal('Rejected'); }}>
                    Reject
                  </Menu.Item>
                )}
                <Menu.Divider />
                <Menu.Item color="red" leftSection={<IconTrash size={14} />} onClick={() => { if (window.confirm(`Delete ${uc.name}? This cannot be undone.`)) remove.mutate(undefined); }}>
                  Delete use case
                </Menu.Item>
              </Menu.Dropdown>
            </Menu>
          )}
        </Group>
      </Group>

      {uc.state === 'Active' && data.health_suggestion.health !== uc.health && (
        <div className="rv-suggest" role="status">
          <span className="rv-chip" style={{color: 'var(--rv-review)', background: 'color-mix(in srgb, var(--rv-review) 16%, transparent)'}}>
            <i style={{background: 'var(--rv-review)'}} />
            Rules suggest: {data.health_suggestion.health}
          </span>
          <Text size="sm" style={{flex: 1, minWidth: 220}}>
            {data.health_suggestion.reasons.length ? data.health_suggestion.reasons.join(' · ') : 'Recorded facts no longer show a risk.'}
          </Text>
          <Button size="xs" color="brand" disabled={!editable} loading={acceptHealth.isPending} onClick={() => acceptHealth.mutate(undefined)}>
            Mark {data.health_suggestion.health}
          </Button>
        </div>
      )}

      <Paper className="rv-card" p="sm">
        <div className="rv-stepper" style={{gridTemplateColumns: `repeat(${data.stages.length}, minmax(84px, 1fr))`}}>
          {data.stages.map((s, i) => {
            const clickable = can.manager && s.name !== uc.stage;
            return (
              <UnstyledButton
                key={s.name}
                className="rv-step"
                data-state={i < stageIdx ? 'done' : i === stageIdx ? 'current' : 'todo'}
                data-clickable={clickable || undefined}
                disabled={!clickable}
                title={clickable ? `Move to ${s.name}` : undefined}
                onClick={() => clickable && move(s.name)}
              >
                <b>{s.name}</b>
                <span>{i < stageIdx ? 'Done' : i === stageIdx ? `Since ${fmtDate(uc.stage_entered_at).replace(/, \d{4}$/, '')}` : s.sla_days ? `SLA ${s.sla_days}d` : '—'}</span>
              </UnstyledButton>
            );
          })}
        </div>
      </Paper>

      <Tabs value={tab} onChange={(v) => setTab(v ?? 'summary')} keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="summary">Summary</Tabs.Tab>
          <Tabs.Tab value="overview">Details</Tabs.Tab>
          <Tabs.Tab value="checklist">Checklist ({pct(data.checklist.filter((c) => c.status !== 'Open').length, data.checklist.length)}%)</Tabs.Tab>
          <Tabs.Tab value="work">Actions &amp; dependencies</Tabs.Tab>
          <Tabs.Tab value="effort">Effort</Tabs.Tab>
          <Tabs.Tab value="architecture">Architecture</Tabs.Tab>
          <Tabs.Tab value="activity">Activity</Tabs.Tab>
          {live && <Tabs.Tab value="live">Live</Tabs.Tab>}
        </Tabs.List>
        <Tabs.Panel value="summary" pt="md">
          <Summary data={data} people={people} slaPct={slaPct} over={over} onTab={setTab} />
        </Tabs.Panel>
        <Tabs.Panel value="overview" pt="md">
          <Overview data={data} people={people} editable={editable} customFields={portfolio.data?.custom_fields ?? []} />
        </Tabs.Panel>
        <Tabs.Panel value="checklist" pt="md">
          <ChecklistPanel data={data} people={people} editable={editable} />
        </Tabs.Panel>
        <Tabs.Panel value="work" pt="md">
          <WorkPanel data={data} people={people} editable={editable} />
        </Tabs.Panel>
        <Tabs.Panel value="effort" pt="md">
          <EffortPanel data={data} people={people} editable={editable} />
        </Tabs.Panel>
        <Tabs.Panel value="architecture" pt="md">
          <CasePath caseId={id} />
          <Suspense fallback={<Loading />}>
            <ArchitectureEditor caseId={id} caseName={uc.name} editable={editable} canApprove={can.manager} />
          </Suspense>
        </Tabs.Panel>
        <Tabs.Panel value="activity" pt="md">
          <ActivityPanel data={data} />
        </Tabs.Panel>
        {live && (
          <Tabs.Panel value="live" pt="md">
            <LiveTab caseId={id} caseName={uc.name} />
          </Tabs.Panel>
        )}
      </Tabs>

      {dialog}
      <Modal opened={stateModal !== null} onClose={() => setStateModal(null)} title={stateModal === 'Rejected' ? 'Reject this use case' : 'Put this use case on hold'}>
        <Stack>
          <Textarea label="Reason (required)" autosize minRows={3} value={stateReason} onChange={(e) => setStateReason(e.currentTarget.value)} data-autofocus />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setStateModal(null)}>
              Cancel
            </Button>
            <Button color={stateModal === 'Rejected' ? 'red' : 'orange'} disabled={stateReason.trim().length < 3} loading={setState.isPending} onClick={() => stateModal && setState.mutate({state: stateModal, reason: stateReason.trim()})}>
              {stateModal === 'Rejected' ? 'Reject' : 'Put on hold'}
            </Button>
          </Group>
        </Stack>
      </Modal>
      <Modal opened={update !== null} onClose={() => setUpdate(null)} title="Stakeholder update draft" size="lg">
        {update && (
          <Stack>
            <ModeTag mode={update.mode} />
            <Textarea value={update.message} autosize minRows={5} onChange={(e) => setUpdate({...update, message: e.currentTarget.value})} />
            <Alert color="gray">Nothing is sent from here. Copy the text into your email or chat.</Alert>
            <Group justify="flex-end">
              <Button onClick={() => void navigator.clipboard?.writeText(update.message)}>Copy</Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </Stack>
  );
}

function daysUntil(iso: string): number {
  const [y, m, d] = iso.split('-').map(Number);
  const now = new Date();
  return Math.round((Date.UTC(y, m - 1, d) - Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())) / 864e5);
}

/** Read-first view: what a sponsor or lead needs at a glance. Editing lives on the Details tab. */
function Summary({data, people, slaPct, over, onTab}: {data: UseCaseDetail; people: Person[]; slaPct: number; over: boolean; onTab: (t: string) => void}) {
  const uc = data.use_case;
  const name = (pid: string | null) => people.find((p) => p.id === pid)?.name ?? '';
  const owner = name(uc.owner_id);
  const stepItems = data.checklist.filter((c) => c.stage === uc.stage);
  const done = data.checklist.filter((c) => c.status !== 'Open').length;
  const target = uc.target_date ? daysUntil(uc.target_date) : null;
  const openActions = data.actions.filter((a) => !['Done', 'Not applicable'].includes(a.state));
  const openDeps = data.dependencies.filter((d) => d.status !== 'Closed');
  const weeks = Object.entries(
    data.effort.filter((e) => e.kind === 'Planned' && !e.opening).reduce<Record<string, number>>((acc, e) => ({...acc, [e.week]: (acc[e.week] ?? 0) + e.days}), {}),
  ).sort(([a], [b]) => a.localeCompare(b));
  const wmax = Math.max(1, ...weeks.map(([, v]) => v));
  const slaColor = !data.sla_days ? 'var(--rv-hold)' : over ? 'var(--rv-blocked)' : slaPct > 75 ? 'var(--rv-risk)' : 'var(--rv-brand)';
  return (
    <Stack gap="md">
      <div className="rv-facts">
        <Paper className="rv-card rv-fact">
          <Text className="rv-eyebrow">Delivery lead</Text>
          <Group gap="sm" wrap="nowrap">
            <PersonAvatar name={owner} size={36} />
            <div>
              <Text fw={700}>{owner || 'Not assigned'}</Text>
              {!owner && (
                <Text size="xs" c="dimmed">
                  Assign one on the Details tab
                </Text>
              )}
            </div>
          </Group>
        </Paper>
        <Paper className="rv-card rv-fact">
          <Text className="rv-eyebrow">Business sponsor</Text>
          <Text fw={700}>{uc.sponsor || 'Not set'}</Text>
        </Paper>
        <Paper className="rv-card rv-fact">
          <Text className="rv-eyebrow">{uc.date_type || 'Target'} date</Text>
          <span className="rv-fact-big">{uc.target_date ? fmtDate(uc.target_date) : 'Not set'}</span>
          {target !== null && (
            <Badge variant="light" color={target < 0 ? 'red' : target < 21 ? 'yellow' : 'teal'} style={{alignSelf: 'flex-start'}}>
              {target < 0 ? `${Math.abs(target)} days overdue` : `${target} days to go`}
            </Badge>
          )}
        </Paper>
        <Paper className="rv-card rv-fact">
          <Text className="rv-eyebrow">Time in {uc.stage}</Text>
          <Group gap="sm" wrap="nowrap">
            <Ring size={54} stroke={7} parts={[{value: slaPct || 0, color: slaColor}, {value: 100 - (slaPct || 0), color: 'transparent'}]} track="var(--rv-tint)" label={`${data.days_in_stage} days in ${uc.stage}`}>
              <Text fw={700} size="xs">
                {data.days_in_stage}d
              </Text>
            </Ring>
            <div>
              <Text fw={700}>{data.sla_days ? `${data.days_in_stage} of ${data.sla_days} days` : `${data.days_in_stage} days`}</Text>
              <Text size="xs" c={over ? 'red' : 'dimmed'}>
                {data.sla_days ? (over ? `${data.days_in_stage - data.sla_days} days over SLA` : `${data.sla_days - data.days_in_stage} days left in SLA`) : 'No SLA in this stage'}
              </Text>
            </div>
          </Group>
        </Paper>
      </div>

      <Paper className="rv-card" p="md">
        <Stack gap="sm">
          <Group justify="space-between">
            <Text className="rv-eyebrow">Business outcome</Text>
            <HealthChip row={{state: uc.state, health: uc.health, health_suggested: data.health_suggestion.health}} />
          </Group>
          <Text className="rv-outcome">{uc.summary || 'No outcome written yet.'}</Text>
          {uc.next_milestone && (
            <Text size="sm" c="dimmed">
              <Text span fw={600} c="var(--mantine-color-text)">
                Next milestone:
              </Text>{' '}
              {uc.next_milestone}
            </Text>
          )}
          <Group gap="sm" wrap="nowrap">
            <Text size="xs" c="dimmed" style={{whiteSpace: 'nowrap'}}>
              Lifecycle checklist
            </Text>
            <div className="rv-progress" style={{flex: 1}}>
              <i style={{width: `${pct(done, data.checklist.length)}%`}} />
            </div>
            <Text size="sm" fw={700}>
              {done} / {data.checklist.length}
            </Text>
          </Group>
        </Stack>
      </Paper>

      <div className="rv-uc-cols">
        <Paper className="rv-card" p="md">
          <Group justify="space-between" mb="sm">
            <Title order={4}>{uc.stage} checklist</Title>
            <Anchor size="xs" component="button" onClick={() => onTab('checklist')}>
              Open checklist
            </Anchor>
          </Group>
          {uc.state === 'Active' && data.next_stage && (
            <div className="rv-gate">
              <div>
                <Text fw={600}>Ready for {data.next_stage}?</Text>
                <Text size="xs" c="dimmed">
                  {data.gate_errors.length ? data.gate_errors.join('. ') : 'All gate checks pass.'}
                </Text>
              </div>
              <Badge variant="light" color={data.gate_errors.length ? 'yellow' : 'teal'}>
                {data.gate_errors.length ? 'Not yet' : 'Ready'}
              </Badge>
            </div>
          )}
          <ul className="rv-list" style={{marginTop: 8}}>
            {stepItems.map((c) => (
              <li key={c.id}>
                <span className="rv-tick" data-on={c.status === 'Done' || undefined}>
                  {c.status === 'Done' && <IconCheck size={12} stroke={3} />}
                </span>
                <div>
                  <Text size="sm">{c.title}</Text>
                  {c.hint && (
                    <Text size="xs" c="dimmed">
                      {c.hint}
                    </Text>
                  )}
                </div>
                <Badge size="sm" variant="light" color={c.status === 'Done' ? 'teal' : 'gray'}>
                  {c.status}
                </Badge>
              </li>
            ))}
            {stepItems.length === 0 && (
              <Text size="sm" c="dimmed">
                No checklist steps in this stage.
              </Text>
            )}
          </ul>
        </Paper>
        <Stack gap="md">
          <Paper className="rv-card" p="md">
            <Group justify="space-between" mb="sm">
              <Title order={4}>Actions and dependencies</Title>
              <Anchor size="xs" component="button" onClick={() => onTab('work')}>
                Manage
              </Anchor>
            </Group>
            {openActions.length + openDeps.length === 0 ? (
              <Text size="sm" c="dimmed">
                No open actions or dependencies.
              </Text>
            ) : (
              <ul className="rv-list">
                {openActions.map((a) => {
                  const overdue = !!a.due && daysUntil(a.due) < 0;
                  return (
                    <li key={a.id}>
                      <PersonAvatar name={name(a.owner_id)} size={22} />
                      <div>
                        <Text size="sm">{a.name}</Text>
                        <Text size="xs" c="dimmed">
                          {name(a.owner_id) || 'Unassigned'}
                          {a.due ? ` · due ${fmtDate(a.due)}` : ''}
                        </Text>
                      </div>
                      <Badge size="sm" variant="light" color={overdue ? 'red' : 'gray'}>
                        {overdue ? 'Overdue' : a.state}
                      </Badge>
                    </li>
                  );
                })}
                {openDeps.map((d) => (
                  <li key={d.id}>
                    <span className="rv-tick" style={{borderColor: 'var(--rv-risk)'}} />
                    <div>
                      <Text size="sm">{d.name}</Text>
                      <Text size="xs" c="dimmed">
                        {name(d.owner_id) || 'No owner'} · open since {fmtDate(d.opened_at)}
                      </Text>
                    </div>
                    <Badge size="sm" variant="light" color={d.owner_id ? 'yellow' : 'red'}>
                      {d.owner_id ? d.status : 'No owner'}
                    </Badge>
                  </li>
                ))}
              </ul>
            )}
          </Paper>
          {weeks.length > 0 && (
            <Paper className="rv-card" p="md">
              <Group justify="space-between" mb="sm">
                <Title order={4}>Planned effort</Title>
                <Text size="xs" c="dimmed">
                  {weeks.reduce((a, [, v]) => a + v, 0)} person-days
                </Text>
              </Group>
              <div className="rv-weeks">
                {weeks.slice(0, 8).map(([w, v]) => (
                  <div key={w}>
                    <Text span size="xs" fw={600} c="var(--mantine-color-text)">
                      {v}
                    </Text>
                    <i style={{height: Math.round((v / wmax) * 56) + 4}} />
                    <span>{shortWeek(w)}</span>
                  </div>
                ))}
              </div>
            </Paper>
          )}
          <Paper className="rv-card" p="md">
            <Group justify="space-between" mb="sm">
              <Title order={4}>Recent activity</Title>
              <Anchor size="xs" component="button" onClick={() => onTab('activity')}>
                All activity
              </Anchor>
            </Group>
            <ul className="rv-feed">
              {data.activity.slice(0, 5).map((a) => (
                <li key={a.id}>
                  <Text size="sm">{a.what}</Text>
                  <Text size="xs" c="dimmed">
                    {a.who} · {ago(a.at)}
                  </Text>
                </li>
              ))}
              {data.activity.length === 0 && (
                <li>
                  <Text size="sm">Created</Text>
                  <Text size="xs" c="dimmed">
                    {fmtDate(uc.created_at)}
                  </Text>
                </li>
              )}
            </ul>
          </Paper>
        </Stack>
      </div>
    </Stack>
  );
}

function Overview({data, people, editable, customFields}: {data: UseCaseDetail; people: Person[]; editable: boolean; customFields: {key: string; label: string; field_type: string}[]}) {
  const uc = data.use_case;
  const initial = useMemo(() => toForm(uc), [uc]);
  const [form, setForm] = useState<Form>(initial);
  useEffect(() => setForm(initial), [initial]);
  const changed = Object.keys(form).filter((k) => (form[k] ?? '') !== (initial[k] ?? ''));
  const save = useAction(() => patch(`/api/use-cases/${uc.id}`, {version: uc.version, fields: Object.fromEntries(changed.map((k) => [k, form[k] === '' && ['owner_id', 'target_date'].includes(k) ? null : form[k]]))}), {ok: 'Saved'});
  const set = (k: string) => (v: string | null) => setForm((f) => ({...f, [k]: v ?? ''}));
  const text = (k: string, label: string, rows = 3) => (
    <Textarea label={label} value={form[k] ?? ''} onChange={(e) => set(k)(e.currentTarget.value)} autosize minRows={rows} maxRows={10} readOnly={!editable} />
  );
  return (
    <Stack>
      <SimpleGrid cols={{base: 1, md: 3}}>
        <TextInput label="Name" value={form.name ?? ''} onChange={(e) => set('name')(e.currentTarget.value)} readOnly={!editable} />
        <Select label="Priority" data={PRIORITIES} value={form.priority} onChange={set('priority')} readOnly={!editable} allowDeselect={false} />
        <Select label="Health" data={HEALTHS} value={form.health} onChange={set('health')} readOnly={!editable} allowDeselect={false} />
        <PersonSelect people={people} label="Delivery lead" value={form.owner_id || null} onChange={set('owner_id')} readOnly={!editable} />
        <TextInput label="Business sponsor" value={form.sponsor ?? ''} onChange={(e) => set('sponsor')(e.currentTarget.value)} readOnly={!editable} />
        <Group grow gap="xs" align="flex-end">
          <TextInput type="date" label="Date" value={form.target_date ?? ''} onChange={(e) => set('target_date')(e.currentTarget.value)} readOnly={!editable} />
          <Select data={['Target', 'Committed']} label="Type" value={form.date_type} onChange={set('date_type')} readOnly={!editable} allowDeselect={false} />
        </Group>
      </SimpleGrid>
      {text('summary', 'Business outcome', 2)}
      {text('next_milestone', 'Next milestone', 2)}
      <SimpleGrid cols={{base: 1, md: 2}}>
        {text('requested', 'Business requested')}
        {text('offered', 'Engineering offered')}
        {text('agreed', 'Agreed scope')}
        {text('conditions', 'Conditions and constraints')}
      </SimpleGrid>
      {customFields.length > 0 && (
        <SimpleGrid cols={{base: 1, md: 3}}>
          {customFields.map((f) => (
            <TextInput key={f.key} label={f.label} type={f.field_type === 'date' ? 'date' : f.field_type === 'number' ? 'number' : 'text'} value={form[`cf.${f.key}`] ?? ''} onChange={(e) => set(`cf.${f.key}`)(e.currentTarget.value)} readOnly={!editable} />
          ))}
        </SimpleGrid>
      )}
      <Group justify="space-between">
        <Text size="xs" c="dimmed">
          Created {fmtDate(uc.created_at)} · updated {ago(uc.updated_at)} · in {uc.stage} since {fmtDate(uc.stage_entered_at)}
        </Text>
        {editable && (
          <Group>
            <Button variant="default" disabled={!changed.length} onClick={() => setForm(initial)}>
              Discard
            </Button>
            <Button disabled={!changed.length} loading={save.isPending} onClick={() => save.mutate(undefined)}>
              Save {changed.length ? `${changed.length} change${changed.length === 1 ? '' : 's'}` : ''}
            </Button>
          </Group>
        )}
      </Group>
    </Stack>
  );
}

function ChecklistRow({item, people, editable}: {item: ChecklistItem; people: Person[]; editable: boolean}) {
  const [notes, setNotes] = useState(item.notes);
  useEffect(() => setNotes(item.notes), [item.notes]);
  const save = useAction((fields: Record<string, unknown>) => patch(`/api/checklist/${item.id}`, {fields}));
  const remove = useAction(() => del(`/api/checklist/${item.id}`), {ok: 'Step removed'});
  return (
    <Paper withBorder p="sm" radius="md">
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <Stack gap={4} style={{flex: 1}}>
          <Group gap="xs">
            <Checkbox checked={item.status === 'Done'} disabled={!editable} onChange={(e) => save.mutate({status: e.currentTarget.checked ? 'Done' : 'Open'})} label={<Text fw={600} size="sm" td={item.status === 'Done' ? 'line-through' : undefined}>{item.title}</Text>} />
            {item.status === 'N/A' && <Badge color="gray" size="sm">Not applicable</Badge>}
          </Group>
          {item.hint && <Text size="xs" c="dimmed">{item.hint}</Text>}
          <Textarea placeholder="Notes or evidence" size="xs" autosize minRows={1} maxRows={5} value={notes} readOnly={!editable} onChange={(e) => setNotes(e.currentTarget.value)} onBlur={() => notes !== item.notes && save.mutate({notes})} />
        </Stack>
        <Group gap="xs" wrap="nowrap" align="flex-start">
          <SegmentedControl size="xs" disabled={!editable} value={item.status} onChange={(v) => save.mutate({status: v})} data={['Open', 'Done', 'N/A']} />
          <PersonSelect people={people} size="xs" w={140} placeholder="Owner" value={item.owner_id} readOnly={!editable} onChange={(v) => save.mutate({owner_id: v})} />
          <TextInput size="xs" type="date" w={130} value={item.due ?? ''} readOnly={!editable} onChange={(e) => save.mutate({due: e.currentTarget.value || null})} />
          {editable && (
            <Button size="compact-xs" variant="subtle" color="red" onClick={() => remove.mutate(undefined)} aria-label="Remove step">
              <IconTrash size={14} />
            </Button>
          )}
        </Group>
      </Group>
    </Paper>
  );
}

function ChecklistPanel({data, people, editable}: {data: UseCaseDetail; people: Person[]; editable: boolean}) {
  const current = data.use_case.stage;
  const stages = data.stages.map((s) => s.name);
  const [title, setTitle] = useState('');
  const add = useAction(() => post(`/api/use-cases/${data.use_case.id}/checklist`, {stage: current, title: title.trim()}), {ok: 'Step added', onDone: () => setTitle('')});
  const grouped = stages.map((s) => ({stage: s, items: data.checklist.filter((c) => c.stage === s)})).filter((g) => g.items.length || g.stage === current);
  return (
    <Stack>
      {grouped.map((g) => {
        const done = g.items.filter((i) => i.status !== 'Open').length;
        return (
          <Box key={g.stage}>
            <Group gap="xs" mb={6}>
              <Title order={5}>{g.stage}</Title>
              <Badge variant="light" color={done === g.items.length && g.items.length ? 'teal' : 'gray'}>
                {done}/{g.items.length}
              </Badge>
              {g.stage === current && <Badge>Current stage</Badge>}
            </Group>
            <Stack gap={6}>
              {g.items.map((i) => (
                <ChecklistRow key={i.id} item={i} people={people} editable={editable} />
              ))}
              {g.stage === current && editable && (
                <Group gap="xs">
                  <TextInput placeholder={`Add a step to ${current}`} value={title} onChange={(e) => setTitle(e.currentTarget.value)} style={{flex: 1}} onKeyDown={(e) => e.key === 'Enter' && title.trim() && add.mutate(undefined)} />
                  <Button variant="light" disabled={!title.trim()} loading={add.isPending} onClick={() => add.mutate(undefined)}>
                    Add step
                  </Button>
                </Group>
              )}
            </Stack>
          </Box>
        );
      })}
    </Stack>
  );
}

function ActionRow({a, people, editable}: {a: ActionItem; people: Person[]; editable: boolean}) {
  const save = useAction((fields: Record<string, unknown>) => patch(`/api/actions/${a.id}`, {fields, version: a.version}));
  const remove = useAction(() => del(`/api/actions/${a.id}`), {ok: 'Action removed'});
  const overdue = a.due && a.due < new Date().toISOString().slice(0, 10) && !['Done', 'Not applicable'].includes(a.state);
  return (
    <Group gap="xs" wrap="nowrap" align="center">
      <Text size="sm" style={{flex: 1}} fw={500}>
        {a.name}
      </Text>
      <Select size="xs" w={130} data={ACTION_STATES} value={a.state} allowDeselect={false} readOnly={!editable} onChange={(v) => v && save.mutate({state: v})} />
      <PersonSelect people={people} size="xs" w={150} placeholder="Owner" value={a.owner_id} readOnly={!editable} onChange={(v) => save.mutate({owner_id: v})} />
      <TextInput size="xs" type="date" w={140} value={a.due ?? ''} readOnly={!editable} error={overdue ? 'Overdue' : undefined} onChange={(e) => save.mutate({due: e.currentTarget.value || null})} />
      {editable && (
        <Button size="compact-xs" variant="subtle" color="red" onClick={() => remove.mutate(undefined)} aria-label="Remove action">
          <IconTrash size={14} />
        </Button>
      )}
    </Group>
  );
}

function DependencyRow({d, people, editable}: {d: Dependency; people: Person[]; editable: boolean}) {
  const save = useAction((fields: Record<string, unknown>) => patch(`/api/dependencies/${d.id}`, {fields, version: d.version}));
  const [next, setNext] = useState(d.next_action);
  useEffect(() => setNext(d.next_action), [d.next_action]);
  return (
    <Paper withBorder p="sm" radius="md">
      <Stack gap={6}>
        <Group gap="xs" wrap="nowrap">
          <Text fw={600} size="sm" style={{flex: 1}}>
            {d.name}
          </Text>
          <Text size="xs" c="dimmed">
            open {ago(d.opened_at)}
          </Text>
          <Select size="xs" w={120} data={DEP_STATUSES} value={d.status} allowDeselect={false} readOnly={!editable} onChange={(v) => v && save.mutate({status: v})} />
          <PersonSelect people={people} size="xs" w={150} placeholder="No owner" value={d.owner_id} readOnly={!editable} onChange={(v) => save.mutate({owner_id: v})} />
        </Group>
        <TextInput size="xs" placeholder="Next action" value={next} readOnly={!editable} onChange={(e) => setNext(e.currentTarget.value)} onBlur={() => next !== d.next_action && save.mutate({next_action: next})} />
      </Stack>
    </Paper>
  );
}

function WorkPanel({data, people, editable}: {data: UseCaseDetail; people: Person[]; editable: boolean}) {
  const id = data.use_case.id;
  const [name, setName] = useState('');
  const [depName, setDepName] = useState('');
  const addAction = useAction(() => post(`/api/use-cases/${id}/actions`, {fields: {name: name.trim()}}), {ok: 'Action added', onDone: () => setName('')});
  const addDep = useAction(() => post('/api/dependencies', {fields: {name: depName.trim(), use_case_ids: [id]}}), {ok: 'Dependency added', onDone: () => setDepName('')});
  return (
    <SimpleGrid cols={{base: 1, lg: 2}} spacing="lg">
      <Stack>
        <Title order={5}>Actions</Title>
        {data.actions.length === 0 && <EmptyState title="No actions yet">Track follow-ups here so they show up in reminders and reports.</EmptyState>}
        <Stack gap={8}>
          {data.actions.map((a) => (
            <ActionRow key={a.id} a={a} people={people} editable={editable} />
          ))}
        </Stack>
        {editable && (
          <Group gap="xs">
            <TextInput placeholder="New action" value={name} onChange={(e) => setName(e.currentTarget.value)} style={{flex: 1}} onKeyDown={(e) => e.key === 'Enter' && name.trim() && addAction.mutate(undefined)} />
            <Button variant="light" disabled={!name.trim()} loading={addAction.isPending} onClick={() => addAction.mutate(undefined)}>
              Add action
            </Button>
          </Group>
        )}
      </Stack>
      <Stack>
        <Title order={5}>Dependencies</Title>
        {data.dependencies.length === 0 && <EmptyState title="No dependencies">Add anything outside the team that this use case is waiting for.</EmptyState>}
        {data.dependencies.map((d) => (
          <DependencyRow key={d.id} d={d} people={people} editable={editable} />
        ))}
        {editable && (
          <Group gap="xs">
            <TextInput placeholder="New dependency" value={depName} onChange={(e) => setDepName(e.currentTarget.value)} style={{flex: 1}} onKeyDown={(e) => e.key === 'Enter' && depName.trim() && addDep.mutate(undefined)} />
            <Button variant="light" disabled={!depName.trim()} loading={addDep.isPending} onClick={() => addDep.mutate(undefined)}>
              Add dependency
            </Button>
          </Group>
        )}
      </Stack>
    </SimpleGrid>
  );
}

function EffortPanel({data, people, editable}: {data: UseCaseDetail; people: Person[]; editable: boolean}) {
  const id = data.use_case.id;
  const [resource, setResource] = useState<string | null>(null);
  const [week, setWeek] = useState('');
  const [kind, setKind] = useState<string>('Actual');
  const [days, setDays] = useState<number | string>(1);
  const add = useAction(() => post('/api/effort', {fields: {resource_id: resource, use_case_id: id, week, kind, days: Number(days)}}), {ok: 'Effort added'});
  const remove = useAction((e: EffortEntry) => del(`/api/effort/${e.id}`), {ok: 'Entry removed'});
  const names = new Map(people.map((p) => [p.id, p.name]));
  const totals = data.effort.reduce((a, e) => ({...a, [e.kind]: (a[e.kind] ?? 0) + e.days}), {} as Record<string, number>);
  return (
    <Stack>
      <Group gap="lg">
        <Text size="sm">
          <b>{totals.Actual ?? 0}</b> person-days actual
        </Text>
        <Text size="sm">
          <b>{totals.Planned ?? 0}</b> person-days planned
        </Text>
      </Group>
      {data.effort.length === 0 && <EmptyState title="No effort recorded">Add actual or planned person-days for this use case.</EmptyState>}
      <Stack gap={4}>
        {data.effort.map((e) => (
          <Group key={e.id} gap="sm" wrap="nowrap">
            <Badge color={e.kind === 'Actual' ? 'brand' : 'blue'} variant="light" w={80}>
              {e.kind}
            </Badge>
            <Text size="sm" w={90}>
              Week of {shortWeek(e.week)}
            </Text>
            <Text size="sm" w={160}>
              {names.get(e.resource_id) ?? e.resource_id}
            </Text>
            <Text size="sm" w={70} fw={600}>
              {e.days} d
            </Text>
            <Text size="sm" c="dimmed" style={{flex: 1}}>
              {e.note}
            </Text>
            {editable && (
              <Button size="compact-xs" variant="subtle" color="red" onClick={() => remove.mutate(e)} aria-label="Remove entry">
                <IconTrash size={14} />
              </Button>
            )}
          </Group>
        ))}
      </Stack>
      {editable && (
        <Group gap="xs" align="flex-end">
          <PersonSelect people={people} label="Person" value={resource} onChange={setResource} w={180} />
          <TextInput type="date" label="Week starting" value={week} onChange={(e) => setWeek(e.currentTarget.value)} />
          <Select label="Type" data={['Actual', 'Planned']} value={kind} onChange={(v) => setKind(v ?? 'Actual')} w={110} allowDeselect={false} />
          <NumberInput label="Days" min={0} max={7} step={0.5} value={days} onChange={setDays} w={90} />
          <Button variant="light" disabled={!resource || !week} loading={add.isPending} onClick={() => add.mutate(undefined)}>
            Add
          </Button>
        </Group>
      )}
    </Stack>
  );
}

function ActivityPanel({data}: {data: UseCaseDetail}) {
  if (!data.activity.length) return <EmptyState title="No activity yet">Changes to this use case are recorded here with who made them and why.</EmptyState>;
  return (
    <Stack gap="xs">
      {data.activity.map((a) => (
        <Paper key={a.id} withBorder p="sm" radius="md">
          <Group justify="space-between" wrap="nowrap">
            <Text size="sm" fw={600}>
              {a.what}
            </Text>
            <Text size="xs" c="dimmed">
              {a.who} · {fmtDateTime(a.at)}
            </Text>
          </Group>
          {a.reason && (
            <Text size="sm" c="orange.8">
              Reason: {a.reason}
            </Text>
          )}
          {a.changes.slice(0, 4).map((c, i) => (
            <Text key={i} size="xs" c="dimmed">
              {c.path.split('/').slice(2).join(' / ') || c.path}: {describeValue(c.before)} → {describeValue(c.after)}
            </Text>
          ))}
        </Paper>
      ))}
    </Stack>
  );
}
