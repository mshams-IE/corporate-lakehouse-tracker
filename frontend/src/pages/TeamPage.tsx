import {ActionIcon, Alert, Badge, Button, Group, Modal, NumberInput, Paper, ScrollArea, Select, SimpleGrid, Stack, Table, Text, TextInput, Title, Tooltip} from '@mantine/core';
import {IconPencil, IconPlus, IconTrash} from '@tabler/icons-react';
import {useQuery} from '@tanstack/react-query';
import {useState} from 'react';
import {Link} from 'react-router-dom';
import {del, get, patch, post} from '../api';
import {Chart, palette} from '../components/Chart';
import {EmptyState, ErrorBox, Loading, PageHeader} from '../components/ui';
import {mondayOf, shortWeek} from '../lib/format';
import {useAction, useCan, usePortfolio} from '../lib/hooks';
import type {ReplanPlan, Resource, TeamData} from '../types';

function cellColor(load: number, capacity: number): string {
  if (load <= 0) return 'transparent';
  const r = capacity ? load / capacity : 2;
  if (r > 1) return '#f4c7c3';
  if (r >= 0.8) return '#fbe5b6';
  return '#cfe9e0';
}

export function TeamPage() {
  const can = useCan();
  const team = useQuery({queryKey: ['team'], queryFn: () => get<TeamData>('/api/team')});
  const [cell, setCell] = useState<{resource: Resource; week: string} | null>(null);
  const [editing, setEditing] = useState<Resource | 'new' | null>(null);
  if (team.isLoading) return <Loading />;
  if (team.error || !team.data) return <ErrorBox error={team.error} />;
  const d = team.data;
  const cellMap = new Map(d.cells.map((c) => [`${c.resource_id}|${c.week}`, c]));
  const t = d.totals;

  return (
    <Stack>
      <PageHeader
        title="Team and capacity"
        subtitle="Planned and actual person-days by week. Click a cell to see, add or move allocations."
        actions={
          <Button leftSection={<IconPlus size={16} />} disabled={!can.manager} onClick={() => setEditing('new')}>
            Add team member
          </Button>
        }
      />
      <SimpleGrid cols={{base: 2, md: 5}}>
        {[
          ['Budget', t.budget],
          ['Used', t.used],
          ['Planned', t.planned],
          ['Balance', t.balance],
          ['Headroom', t.headroom],
        ].map(([label, v]) => (
          <Paper key={label as string} withBorder p="sm">
            <Text size="xs" c="dimmed">
              {label}
            </Text>
            <Text fz={24} fw={700} c={label === 'Headroom' && (v as number) < 0 ? 'red' : undefined}>
              {Math.round((v as number) * 10) / 10}
              <Text span size="xs" c="dimmed">
                {' '}
                days
              </Text>
            </Text>
          </Paper>
        ))}
      </SimpleGrid>

      <Paper withBorder p="md">
        <Title order={5} mb="xs">
          Weekly load
        </Title>
        {d.resources.length === 0 ? (
          <EmptyState title="No team members yet">Add the people who deliver the use cases.</EmptyState>
        ) : (
          <ScrollArea>
            <Table withColumnBorders style={{minWidth: 700}} data-testid="heatmap">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Person</Table.Th>
                  {d.weeks.map((w) => (
                    <Table.Th key={w} ta="center" style={{background: w === d.this_week ? '#e6f6f1' : undefined}}>
                      {shortWeek(w)}
                    </Table.Th>
                  ))}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {d.resources.map((r) => (
                  <Table.Tr key={r.id}>
                    <Table.Td>
                      <Text size="sm" fw={600}>
                        {r.name}
                      </Text>
                      <Text size="xs" c="dimmed">
                        {r.role_label || r.team} · {r.capacity_per_week}d/wk
                      </Text>
                    </Table.Td>
                    {d.weeks.map((w) => {
                      const c = cellMap.get(`${r.id}|${w}`);
                      const load = (c?.planned ?? 0) + (c?.actual ?? 0);
                      return (
                        <Table.Td key={w} ta="center" p={0} style={{background: cellColor(load, r.capacity_per_week), cursor: 'pointer'}} onClick={() => setCell({resource: r, week: w})}>
                          <Tooltip label={`${c?.actual ?? 0}d actual, ${c?.planned ?? 0}d planned of ${r.capacity_per_week}d`}>
                            <Text size="sm" py={8}>
                              {load ? Math.round(load * 10) / 10 : ''}
                            </Text>
                          </Tooltip>
                        </Table.Td>
                      );
                    })}
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </ScrollArea>
        )}
        <Group gap="md" mt="xs">
          <Badge color="teal" variant="light">
            Under 80%
          </Badge>
          <Badge color="yellow" variant="light">
            80 to 100%
          </Badge>
          <Badge color="red" variant="light">
            Over capacity
          </Badge>
        </Group>
      </Paper>

      <SimpleGrid cols={{base: 1, md: 2}}>
        <Paper withBorder p="md">
          <Title order={5}>Cumulative effort</Title>
          <Chart
            height={240}
            option={{
              animation: false,
              tooltip: {trigger: 'axis'},
              legend: {bottom: 0},
              grid: {left: 40, right: 20, top: 20, bottom: 40},
              xAxis: {type: 'category', data: d.burn.map((b) => shortWeek(b.week))},
              yAxis: {type: 'value', name: 'days'},
              series: [
                {name: 'Actual', type: 'line', data: d.burn.map((b) => b.actual), color: palette.teal},
                {name: 'Committed', type: 'line', data: d.burn.map((b) => b.committed), color: palette.orange, lineStyle: {type: 'dashed'}},
              ],
            }}
          />
        </Paper>
        <Paper withBorder p="md">
          <Title order={5} mb="xs">
            By use case
          </Title>
          <ScrollArea h={250}>
            <Table>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Use case</Table.Th>
                  <Table.Th ta="right">Actual</Table.Th>
                  <Table.Th ta="right">Planned</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {[...d.per_case]
                  .sort((a, b) => b.actual + b.planned - (a.actual + a.planned))
                  .map((p) => (
                    <Table.Tr key={p.use_case_id || 'general'}>
                      <Table.Td>{p.use_case_id ? <Link to={`/use-cases/${p.use_case_id}`}>{p.name}</Link> : p.name}</Table.Td>
                      <Table.Td ta="right">{p.actual}</Table.Td>
                      <Table.Td ta="right">{p.planned}</Table.Td>
                    </Table.Tr>
                  ))}
              </Table.Tbody>
            </Table>
          </ScrollArea>
        </Paper>
      </SimpleGrid>

      <Paper withBorder p="md">
        <Title order={5} mb="xs">
          Team
        </Title>
        <Table>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Name</Table.Th>
              <Table.Th>Team</Table.Th>
              <Table.Th>Role</Table.Th>
              <Table.Th ta="right">Capacity (days/week)</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {d.resources.map((r) => (
              <Table.Tr key={r.id}>
                <Table.Td>{r.name}</Table.Td>
                <Table.Td>{r.team}</Table.Td>
                <Table.Td>{r.role_label}</Table.Td>
                <Table.Td ta="right">{r.capacity_per_week}</Table.Td>
                <Table.Td ta="right">
                  {can.manager && (
                    <ActionIcon variant="subtle" aria-label={`Edit ${r.name}`} onClick={() => setEditing(r)}>
                      <IconPencil size={16} />
                    </ActionIcon>
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Paper>

      {cell && <CellDialog data={d} resource={cell.resource} week={cell.week} onClose={() => setCell(null)} />}
      {editing && <ResourceDialog resource={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
    </Stack>
  );
}

function ResourceDialog({resource, onClose}: {resource: Resource | null; onClose: () => void}) {
  const [name, setName] = useState(resource?.name ?? '');
  const [teamName, setTeamName] = useState(resource?.team ?? '');
  const [role, setRole] = useState(resource?.role_label ?? '');
  const [capacity, setCapacity] = useState<number | string>(resource?.capacity_per_week ?? 5);
  const fields = {name: name.trim(), team: teamName, role_label: role, capacity_per_week: Number(capacity)};
  const save = useAction(() => (resource ? patch(`/api/resources/${resource.id}`, {fields, version: resource.version}) : post('/api/resources', {fields})), {ok: 'Saved', onDone: onClose});
  const remove = useAction(() => del(`/api/resources/${resource!.id}`), {ok: 'Team member removed', onDone: onClose});
  return (
    <Modal opened onClose={onClose} title={resource ? `Edit ${resource.name}` : 'Add team member'}>
      <Stack>
        <TextInput label="Name" value={name} onChange={(e) => setName(e.currentTarget.value)} data-autofocus />
        <Group grow>
          <TextInput label="Team" value={teamName} onChange={(e) => setTeamName(e.currentTarget.value)} />
          <TextInput label="Role" value={role} onChange={(e) => setRole(e.currentTarget.value)} />
        </Group>
        <NumberInput label="Capacity (days per week)" min={0} max={7} step={0.5} value={capacity} onChange={setCapacity} />
        <Group justify="space-between">
          {resource ? (
            <Button color="red" variant="light" leftSection={<IconTrash size={14} />} loading={remove.isPending} onClick={() => remove.mutate(undefined)}>
              Remove
            </Button>
          ) : (
            <span />
          )}
          <Button disabled={!name.trim()} loading={save.isPending} onClick={() => save.mutate(undefined)}>
            Save
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function CellDialog({data, resource, week, onClose}: {data: TeamData; resource: Resource; week: string; onClose: () => void}) {
  const can = useCan();
  const portfolio = usePortfolio();
  const entries = data.entries.filter((e) => e.resource_id === resource.id && e.week === week);
  const [useCase, setUseCase] = useState<string | null>(null);
  const [kind, setKind] = useState<string>(week > data.this_week ? 'Planned' : 'Actual');
  const [days, setDays] = useState<number | string>(1);
  const [step, setStep] = useState('');
  const [moveId, setMoveId] = useState<string | null>(null);
  const [target, setTarget] = useState(mondayOf(data.this_week));
  const [plan, setPlan] = useState<ReplanPlan | null>(null);
  const [planError, setPlanError] = useState('');

  const add = useAction(() => post('/api/effort', {fields: {resource_id: resource.id, use_case_id: useCase, week, kind, days: Number(days), step}}), {ok: 'Entry added'});
  const remove = useAction((id: string) => del(`/api/effort/${id}`), {ok: 'Entry removed'});
  const update = useAction(({id, v}: {id: string; v: number}) => patch(`/api/effort/${id}`, {fields: {days: v}}), {ok: 'Updated'});
  const preview = useAction((id: string) => post<ReplanPlan>('/api/team/replan', {entry_id: id, week: target}), {
    silent: true,
    onDone: (p) => {
      setPlan(p);
      setPlanError('');
    },
  });
  const applyPlan = useAction(() => post('/api/team/replan/apply', {entry_id: moveId, week: target}), {ok: 'Plan updated', onDone: onClose});
  const names = new Map((portfolio.data?.rows ?? []).map((r) => [r.id, r.name]));
  const runPreview = (id: string) => {
    setMoveId(id);
    setPlan(null);
    preview.mutateAsync(id).catch((e: Error) => setPlanError(e.message));
  };

  return (
    <Modal opened onClose={onClose} size="lg" title={`${resource.name}, week of ${shortWeek(week)}`}>
      <Stack>
        {entries.length === 0 && <Text size="sm" c="dimmed">Nothing recorded for this week.</Text>}
        {entries.map((e) => (
          <Paper key={e.id} withBorder p="xs">
            <Group justify="space-between" wrap="nowrap">
              <div>
                <Text size="sm" fw={600}>
                  {e.use_case_name}
                </Text>
                <Text size="xs" c="dimmed">
                  {e.kind}
                  {e.step ? ` · ${e.step}` : ''}
                </Text>
              </div>
              <Group gap="xs" wrap="nowrap">
                <NumberInput w={90} size="xs" min={0} step={0.5} defaultValue={e.days} disabled={!can.contributor} onBlur={(ev) => Number(ev.currentTarget.value) !== e.days && update.mutate({id: e.id, v: Number(ev.currentTarget.value)})} aria-label="Days" />
                {e.kind === 'Planned' && e.use_case_id && can.contributor && (
                  <Button size="compact-sm" variant="light" onClick={() => runPreview(e.id)}>
                    Pull forward
                  </Button>
                )}
                {can.contributor && (
                  <ActionIcon color="red" variant="subtle" aria-label="Remove entry" onClick={() => remove.mutate(e.id)}>
                    <IconTrash size={16} />
                  </ActionIcon>
                )}
              </Group>
            </Group>
          </Paper>
        ))}

        {moveId && (
          <Paper withBorder p="sm" bg="var(--mantine-color-gray-0)">
            <Text fw={600} size="sm" mb={4}>
              Pull this allocation forward
            </Text>
            <Group align="flex-end">
              <TextInput type="date" label="Earlier week" value={target} onChange={(e) => setTarget(e.currentTarget.value)} />
              <Button variant="default" loading={preview.isPending} onClick={() => runPreview(moveId)}>
                Preview
              </Button>
            </Group>
            {planError && <Alert color="yellow" mt="xs">{planError}</Alert>}
            {plan && (
              <Stack gap={4} mt="xs">
                <Text size="sm">
                  {plan.moves.length} allocation{plan.moves.length === 1 ? '' : 's'} for {plan.person} would move (capacity {plan.capacity}d/week).
                </Text>
                {plan.moves.map((m) => (
                  <Text key={m.id} size="sm">
                    {names.get(m.caseId) ?? 'General'}: {m.days}d, {shortWeek(m.from)} → {shortWeek(m.to)}
                  </Text>
                ))}
                <Group justify="flex-end">
                  <Button loading={applyPlan.isPending} onClick={() => applyPlan.mutate(undefined)}>
                    Apply plan
                  </Button>
                </Group>
              </Stack>
            )}
          </Paper>
        )}

        {can.contributor && (
          <Paper withBorder p="sm">
            <Text fw={600} size="sm" mb={4}>
              Add an entry
            </Text>
            <Group align="flex-end" grow>
              <Select label="Use case" clearable searchable placeholder="General" data={(portfolio.data?.rows ?? []).map((r) => ({value: r.id, label: r.name}))} value={useCase} onChange={setUseCase} />
              <Select label="Type" data={['Actual', 'Planned']} value={kind} onChange={(v) => setKind(v ?? 'Actual')} allowDeselect={false} />
              <NumberInput label="Days" min={0} step={0.5} value={days} onChange={setDays} />
            </Group>
            <Group align="flex-end" mt="xs">
              <TextInput style={{flex: 1}} label="Step" placeholder="For example: Build" value={step} onChange={(e) => setStep(e.currentTarget.value)} />
              <Button disabled={Number(days) <= 0} loading={add.isPending} onClick={() => add.mutate(undefined)}>
                Add
              </Button>
            </Group>
          </Paper>
        )}
      </Stack>
    </Modal>
  );
}
