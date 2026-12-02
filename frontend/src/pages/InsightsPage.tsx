import {Alert, Anchor, Badge, Button, Group, Paper, Stack, Tabs, Text} from '@mantine/core';
import {useQuery} from '@tanstack/react-query';
import {useState} from 'react';
import {Link} from 'react-router-dom';
import {del, get, post} from '../api';
import {EmptyState, ErrorBox, Loading, PageHeader} from '../components/ui';
import {ago, shortWeek} from '../lib/format';
import {useAction, useAppState, useCan, useNames} from '../lib/hooks';
import type {Advisory, AdvisoryRow} from '../types';

interface ShortlistedProduct {
  id: string;
  title: string;
  evidence: string;
  action: string;
  grain: string;
  sources: string;
  contract: string;
  use_case_ids: string[];
}

const KINDS = [
  {value: 'analysis', label: 'Delivery analysis', blurb: 'Readiness, risks, open decisions and the next actions, in priority order.'},
  {value: 'optimize', label: 'Sequence and capacity', blurb: 'Reorder work and bring allocations forward within weekly capacity.'},
  {value: 'products', label: 'Data products', blurb: 'Reusable data products supported by at least two use cases.'},
];

export function InsightsPage() {
  const [kind, setKind] = useState('analysis');
  const state = useAppState();
  const current = KINDS.find((k) => k.value === kind)!;
  return (
    <Stack>
      <PageHeader title="Insights" subtitle="AI analysis of the live portfolio. Every finding links to the use cases it is based on." />
      {state.data && !state.data.ai.configured && <Alert color="gray">Set CAII_BASE_URL and CAII_MODEL to run analyses. Saved results stay visible.</Alert>}
      <Tabs value={kind} onChange={(v) => setKind(v ?? 'analysis')}>
        <Tabs.List>
          {KINDS.map((k) => (
            <Tabs.Tab key={k.value} value={k.value}>
              {k.label}
            </Tabs.Tab>
          ))}
        </Tabs.List>
      </Tabs>
      <Text size="sm" c="dimmed">
        {current.blurb}
      </Text>
      <AdvisoryPanel key={kind} kind={kind} />
      {kind === 'products' && <Shortlist />}
    </Stack>
  );
}

function CaseLinks({ids}: {ids: string[]}) {
  const {cases} = useNames();
  return (
    <Group gap={6}>
      {ids.map((id) => (
        <Anchor key={id} component={Link} to={`/use-cases/${id}`} size="sm">
          {cases.get(id) ?? id}
        </Anchor>
      ))}
    </Group>
  );
}

function AdvisoryPanel({kind}: {kind: string}) {
  const can = useCan();
  const {data: state} = useAppState();
  const advisory = useQuery({queryKey: ['advisory', kind], queryFn: () => get<Advisory>(`/api/advisory/${kind}`)});
  const run = useAction(() => post<Advisory>(`/api/advisory/${kind}/run`), {ok: 'Analysis updated'});
  const apply = useAction((row: AdvisoryRow) => post('/api/team/replan/apply', {entry_id: row.plan!.entryId, week: row.plan!.week}), {ok: 'Plan applied'});
  const shortlist = useAction((row: AdvisoryRow) => post('/api/products/shortlist', {title: row.title, evidence: row.evidence, action: row.action, grain: row.grain ?? '', sources: row.sources ?? '', contract: row.contract ?? '', use_case_ids: row.caseIds}), {ok: 'Added to shortlist'});
  const {cases} = useNames();

  if (advisory.isLoading) return <Loading />;
  if (advisory.error || !advisory.data) return <ErrorBox error={advisory.error} />;
  const d = advisory.data;
  return (
    <Stack>
      <Group justify="space-between">
        <Text size="xs" c="dimmed">
          {d.at ? `Last run ${ago(d.at)}${d.model ? ` with ${d.model}` : ''}` : 'Not run yet'}
        </Text>
        <Button loading={run.isPending} disabled={!can.contributor || !state?.ai.configured} onClick={() => run.mutate(undefined)}>
          {d.rows.length ? 'Run again' : 'Run analysis'}
        </Button>
      </Group>
      {d.rows.length === 0 && <EmptyState title="No findings yet">Run the analysis to get recommendations based on current data.</EmptyState>}
      {d.rows.map((row, i) => (
        <Paper key={row.id} withBorder p="md">
          <Group justify="space-between" align="flex-start" wrap="nowrap">
            <Group gap="xs" wrap="nowrap" align="flex-start">
              <Badge variant="light" color="gray">
                {i + 1}
              </Badge>
              <div>
                <Text fw={650}>{row.title}</Text>
                <Text size="sm" mt={4}>
                  <Text span fw={600}>
                    Evidence:{' '}
                  </Text>
                  {row.evidence}
                </Text>
                <Text size="sm" mt={4}>
                  <Text span fw={600}>
                    Suggested action:{' '}
                  </Text>
                  {row.action}
                </Text>
                {kind === 'products' && (
                  <Stack gap={2} mt={4}>
                    <Text size="sm">
                      <b>Grain:</b> {row.grain}
                    </Text>
                    <Text size="sm">
                      <b>Sources:</b> {row.sources}
                    </Text>
                    <Text size="sm">
                      <b>Contract:</b> {row.contract}
                    </Text>
                  </Stack>
                )}
                <Group gap={6} mt={6}>
                  <Text size="xs" c="dimmed">
                    Based on
                  </Text>
                  <CaseLinks ids={row.caseIds} />
                </Group>
                {row.plan && (
                  <Alert color="blue" mt="xs" title={`Proposed plan for ${row.plan.person}`}>
                    {row.plan.moves.map((m) => (
                      <Text key={m.id} size="sm">
                        {cases.get(m.caseId) ?? 'General'}: {m.days}d, {shortWeek(m.from)} → {shortWeek(m.to)}
                      </Text>
                    ))}
                  </Alert>
                )}
              </div>
            </Group>
            <Stack gap={6}>
              {row.plan && (
                <Button size="compact-md" disabled={!can.contributor} loading={apply.isPending} onClick={() => apply.mutate(row)}>
                  Apply plan
                </Button>
              )}
              {kind === 'products' && (
                <Button size="compact-md" variant="light" disabled={!can.contributor} loading={shortlist.isPending} onClick={() => shortlist.mutate(row)}>
                  Shortlist
                </Button>
              )}
            </Stack>
          </Group>
        </Paper>
      ))}
    </Stack>
  );
}

function Shortlist() {
  const can = useCan();
  const products = useQuery({queryKey: ['products'], queryFn: () => get<{proposed: AdvisoryRow[]; shortlisted: ShortlistedProduct[]}>('/api/products')});
  const remove = useAction((id: string) => del(`/api/products/${id}`), {ok: 'Removed'});
  if (!products.data?.shortlisted.length) return null;
  return (
    <Stack>
      <Text fw={650}>Shortlisted data products</Text>
      {products.data.shortlisted.map((p) => (
        <Paper key={p.id} withBorder p="md">
          <Group justify="space-between" align="flex-start">
            <div>
              <Text fw={650}>{p.title}</Text>
              <Text size="sm">{p.action}</Text>
              <CaseLinks ids={p.use_case_ids} />
            </div>
            {can.contributor && (
              <Button size="compact-sm" color="red" variant="subtle" onClick={() => remove.mutate(p.id)}>
                Remove
              </Button>
            )}
          </Group>
        </Paper>
      ))}
    </Stack>
  );
}
