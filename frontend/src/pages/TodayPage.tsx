import {Alert, Anchor, Badge, Button, Card, Grid, Group, Paper, SimpleGrid, Stack, Text, Title} from '@mantine/core';
import {IconSparkles} from '@tabler/icons-react';
import {useQuery} from '@tanstack/react-query';
import {Link, useNavigate} from 'react-router-dom';
import {get, post} from '../api';
import {Chart, palette, Sparkline} from '../components/Chart';
import {AlertCard} from '../components/QuickFix';
import {CitedText, EmptyState, ErrorBox, Loading, ModeTag, PageHeader, SourceLink} from '../components/ui';
import {ago, fmtDate, signed} from '../lib/format';
import {useAction, useAppState, useCan} from '../lib/hooks';
import type {TodayData} from '../types';

function Kpi({label, value, delta, series, invert, onClick}: {label: string; value: string | number; delta?: number | string; series?: number[]; invert?: boolean; onClick?: () => void}) {
  const d = typeof delta === 'number' ? delta : 0;
  const bad = invert ? d < 0 : d > 0;
  return (
    <Paper withBorder p="md" radius="md" onClick={onClick} style={{cursor: onClick ? 'pointer' : 'default'}}>
      <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
        {label}
      </Text>
      <Group gap="xs" align="baseline">
        <Title order={2}>{value}</Title>
        {typeof delta === 'number' && d !== 0 && (
          <Text size="xs" c={bad ? 'red' : 'teal'} fw={600}>
            {signed(d)} this week
          </Text>
        )}
      </Group>
      {series && series.length > 1 && <Sparkline values={series} color={bad ? palette.red : palette.teal} />}
    </Paper>
  );
}

export function TodayPage() {
  const navigate = useNavigate();
  const can = useCan();
  const state = useAppState();
  const {data, error, isLoading} = useQuery({queryKey: ['today'], queryFn: () => get<TodayData>('/api/today')});
  const generate = useAction(() => post('/api/today/brief'), {ok: 'Brief refreshed'});

  if (isLoading) return <Loading label="Preparing your brief" />;
  if (error || !data) return <ErrorBox error={error} />;
  if (state.data && !state.data.has_data) {
    return (
      <>
        <PageHeader title="Welcome" subtitle="Your workspace is empty." />
        <Card withBorder p="lg">
          <Stack>
            <Text>Add use cases to start tracking, or bring your existing data across.</Text>
            <Group>
              <Button onClick={() => navigate('/portfolio?new=1')} disabled={!can.contributor}>
                Add the first use case
              </Button>
              <Button variant="light" onClick={() => navigate('/settings')} disabled={!can.manager}>
                Import or load demo data in Settings
              </Button>
            </Group>
          </Stack>
        </Card>
      </>
    );
  }

  const brief = data.brief ?? data.local_brief;
  const fromModel = !!data.brief;
  const k = data.kpis;
  const s = data.trends.series;
  const d = data.trends.deltas;
  const funnel = Object.entries(k.pipeline).filter(([name, n]) => n > 0 || !['On hold', 'Rejected'].includes(name));
  const stageNames = funnel.map(([name]) => name);

  return (
    <>
      <PageHeader title="Today" subtitle={`${fmtDate(data.today)} · ${k.active} active use cases`} actions={<Button variant="light" onClick={() => navigate('/portfolio')}>Open portfolio</Button>} />
      <Card withBorder radius="md" p="md" mb="md" style={{borderLeft: '4px solid #087563'}}>
        <Group justify="space-between" align="flex-start" wrap="nowrap">
          <Stack gap={6}>
            <Group gap="xs">
              <IconSparkles size={18} color="#087563" />
              <Title order={4}>{brief.headline}</Title>
              <ModeTag mode={fromModel ? 'Connected model' : 'Workspace records'} />
              {data.brief?.stale && <Badge color="yellow" variant="light">Out of date</Badge>}
            </Group>
            {brief.lines.map((l, i) => (
              <Group key={i} gap={6} wrap="nowrap" align="flex-start">
                <Text size="sm">•</Text>
                <Text size="sm">
                  <CitedText text={l.text} /> <SourceLink source={l.source} />
                </Text>
              </Group>
            ))}
            {fromModel && data.brief?.at && (
              <Text size="xs" c="dimmed">
                Written {ago(data.brief.at)} by {data.brief.model}. Every line links to its source record.
              </Text>
            )}
          </Stack>
          <Button leftSection={<IconSparkles size={16} />} variant="light" loading={generate.isPending} disabled={!data.ai.configured || !can.contributor} onClick={() => generate.mutate(undefined)}>
            {fromModel ? 'Refresh brief' : 'Write with AI'}
          </Button>
        </Group>
        {!data.ai.configured && (
          <Text size="xs" c="dimmed" mt="xs">
            This brief is composed from workspace records. Connect Cloudera AI Inference in Settings to have a model word it.
          </Text>
        )}
      </Card>

      <SimpleGrid cols={{base: 2, md: 5}} mb="md">
        <Kpi label="Active" value={k.active} delta={d.active} series={s.map((x) => x.active)} onClick={() => navigate('/portfolio')} />
        <Kpi label="At risk or blocked" value={k.at_risk} delta={d.at_risk} series={s.map((x) => x.at_risk)} onClick={() => navigate('/portfolio?health=risk')} />
        <Kpi label="Overdue actions" value={k.overdue_actions} series={s.map((x) => x.overdue_actions)} />
        <Kpi label="Open dependencies" value={k.open_dependencies} delta={d.open_dependencies} series={s.map((x) => x.open_dependencies)} />
        <Kpi label="Person-days left" value={Math.round(k.effort.balance)} delta={d.balance} series={s.map((x) => x.balance)} invert onClick={() => navigate('/team')} />
      </SimpleGrid>

      <Grid>
        <Grid.Col span={{base: 12, lg: 7}}>
          <Group justify="space-between" mb="xs">
            <Title order={4}>Needs your attention</Title>
            <Text size="sm" c="dimmed">
              {data.alerts.length} item{data.alerts.length === 1 ? '' : 's'}, most important first
            </Text>
          </Group>
          <Stack gap="xs">
            {data.alerts.length === 0 && <Alert color="teal">Nothing needs action right now.</Alert>}
            {data.alerts.slice(0, 15).map((a) => (
              <AlertCard key={a.key} alert={a} />
            ))}
            {data.alerts.length > 15 && (
              <Text size="sm" c="dimmed">
                {data.alerts.length - 15} lower priority items are hidden. Fix or snooze the ones above to see them.
              </Text>
            )}
          </Stack>
        </Grid.Col>
        <Grid.Col span={{base: 12, lg: 5}}>
          <Title order={4} mb="xs">
            Pipeline
          </Title>
          <Paper withBorder radius="md" p="xs" mb="md">
            <Chart
              height={Math.max(220, stageNames.length * 28)}
              onEvents={{click: (p: {name: string}) => navigate(`/portfolio?stage=${encodeURIComponent(p.name)}`)}}
              option={{
                animation: false,
                grid: {left: 80, right: 24, top: 8, bottom: 8},
                xAxis: {type: 'value', show: false},
                yAxis: {type: 'category', inverse: true, data: stageNames, axisLine: {show: false}, axisTick: {show: false}},
                tooltip: {trigger: 'item'},
                series: [{type: 'bar', data: funnel.map(([name, n]) => ({value: n, itemStyle: {color: ['On hold', 'Rejected'].includes(name) ? palette.gray : palette.teal}})), label: {show: true, position: 'right'}, barWidth: 16}],
              }}
            />
          </Paper>
          <Title order={4} mb="xs">
            Next 14 days
          </Title>
          <Paper withBorder radius="md" p="sm">
            {data.upcoming.length === 0 ? (
              <EmptyState title="Nothing due">No target dates, actions or steps fall in the next two weeks.</EmptyState>
            ) : (
              <Stack gap={6}>
                {data.upcoming.slice(0, 10).map((u, i) => (
                  <Group key={i} gap="xs" wrap="nowrap" align="flex-start">
                    <Badge size="sm" color={u.overdue ? 'red' : 'gray'} variant="light" w={92} style={{flexShrink: 0}}>
                      {fmtDate(u.date).replace(/, \d{4}$/, '')}
                    </Badge>
                    <Anchor component={Link} to={`/use-cases/${u.use_case_id}`} size="sm" c="dark" lineClamp={2}>
                      {u.title}
                    </Anchor>
                  </Group>
                ))}
              </Stack>
            )}
          </Paper>
        </Grid.Col>
      </Grid>
    </>
  );
}
