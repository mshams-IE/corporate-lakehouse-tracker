import {Alert, Anchor, Badge, Button, Card, Group, Paper, Stack, Text, Title, UnstyledButton} from '@mantine/core';
import {IconCircleCheck, IconClockExclamation, IconLink, IconMessageCircle, IconSparkles, IconUsers} from '@tabler/icons-react';
import {useQuery} from '@tanstack/react-query';
import {motion} from 'framer-motion';
import {useState, type ReactNode} from 'react';
import {Link, useNavigate} from 'react-router-dom';
import {get, post} from '../api';
import {AlertCard} from '../components/QuickFix';
import {HealthLegend, healthCounts, Ring, Spark, StageFlow} from '../components/Revamp';
import {CitedText, EmptyState, ErrorBox, Loading, ModeTag, PageHeader, SourceLink} from '../components/ui';
import {useCopilot} from '../lib/copilot';
import {ago, fmtDate} from '../lib/format';
import {useAction, useAppState, useCan, usePortfolio} from '../lib/hooks';
import {motionDuration, motionStagger, useReducedMotion} from '../lib/motion';
import type {Alert as AlertT, TodayData} from '../types';
import {LiveNowCard} from '../live/LiveNowCard';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function greeting(): string {
  const h = new Date().getHours();
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening';
}

function Kpi({icon, label, value, unit, delta, series, goodWhenUp, to}: {icon: ReactNode; label: string; value: number; unit: string; delta?: number; series?: number[]; goodWhenUp: boolean; to: string}) {
  const tone = !delta ? 'flat' : delta > 0 === goodWhenUp ? 'good' : 'bad';
  return (
    <UnstyledButton component={Link} to={to} className="rv-card rv-kpi">
      <Group justify="space-between" wrap="nowrap">
        <Text className="rv-eyebrow">{label}</Text>
        <span className="rv-kpi-icon">{icon}</span>
      </Group>
      <Group gap={8} align="baseline" wrap="wrap">
        <span className="rv-kpi-value">{value}</span>
        <Text span size="xs" c="dimmed">
          {unit}
        </Text>
        {delta !== undefined && (
          <Text span size="xs" fw={600} className={`rv-delta rv-delta--${tone}`}>
            {delta === 0 ? 'no change this week' : `${delta > 0 ? '▲' : '▼'} ${Math.abs(delta)} this week`}
          </Text>
        )}
      </Group>
      {series && series.length > 1 && <Spark values={series} color={tone === 'bad' ? 'var(--rv-blocked)' : 'var(--rv-brand)'} />}
    </UnstyledButton>
  );
}

const GROUPS: {severity: AlertT['severity']; label: string; show: number}[] = [
  {severity: 'high', label: 'Act now', show: 99},
  {severity: 'medium', label: 'This week', show: 4},
  {severity: 'low', label: 'When you can', show: 2},
];

function Triage({alerts}: {alerts: AlertT[]}) {
  const [all, setAll] = useState(false);
  let hidden = 0;
  return (
    <Stack gap="sm">
      {alerts.length === 0 && <Alert color="teal">Nothing needs action right now.</Alert>}
      {GROUPS.map((g) => {
        const items = alerts.filter((a) => a.severity === g.severity);
        if (!items.length) return null;
        const shown = all ? items : items.slice(0, g.show);
        hidden += items.length - shown.length;
        return (
          <Stack key={g.severity} gap={6}>
            <Group gap={8}>
              <span className={`rv-count rv-count--${g.severity}`}>{items.length}</span>
              <Text className="rv-eyebrow">{g.label}</Text>
            </Group>
            {shown.map((a) => (
              <div key={a.key} className={`rv-alert rv-alert--${a.severity}`}>
                <AlertCard alert={a} />
              </div>
            ))}
          </Stack>
        );
      })}
      {hidden > 0 && (
        <Button variant="subtle" onClick={() => setAll(true)} style={{alignSelf: 'flex-start'}}>
          Show {hidden} more
        </Button>
      )}
    </Stack>
  );
}

export function TodayPage() {
  const navigate = useNavigate();
  const can = useCan();
  const state = useAppState();
  const portfolio = usePortfolio();
  const copilot = useCopilot();
  const reduced = useReducedMotion();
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
  const num = (v: number | string | undefined) => (typeof v === 'number' ? v : undefined);
  const rows = portfolio.data?.rows ?? [];
  const stages = portfolio.data?.stages ?? [];
  const counts = healthCounts(rows);
  const active = rows.filter((r) => r.state === 'Active').length;
  const live = rows.filter((r) => r.state === 'Active' && r.stage === 'Live').length;
  const urgent = counts.risk + counts.blocked;
  const firstName = (state.data?.user ?? '').split(/[\s@._-]/)[0];
  const parts = [
    {key: 'ok', label: 'Healthy', value: counts.ok, color: '#4fd1a5'},
    {key: 'review', label: 'On track, but rules suggest a review', value: counts.review, color: '#ffb35c'},
    {key: 'risk', label: 'At risk', value: counts.risk, color: '#ffd166'},
    {key: 'blocked', label: 'Blocked', value: counts.blocked, color: '#ff7b72'},
  ];
  const rise = (i: number) => (reduced ? {} : {initial: {opacity: 0, y: 8}, animate: {opacity: 1, y: 0}, transition: {duration: motionDuration, delay: i * motionStagger, ease: 'easeOut' as const}});

  return (
    <Stack gap="lg" className="rv-page">
      <motion.section className="rv-hero" aria-label="Portfolio summary" {...rise(0)}>
        <div className="rv-hero-main">
          <Text className="rv-eyebrow rv-on-hero">{fmtDate(data.today)}</Text>
          <Title order={1} className="rv-hero-title">
            {greeting()}
            {firstName && !/^local/i.test(firstName) ? `, ${firstName}` : ''}
          </Title>
          <Text className="rv-on-hero-muted">
            {active} active use cases. {urgent} at risk or blocked, and {counts.review} flagged by delivery rules for a health review.
          </Text>
          <Group gap="lg" mt="md" wrap="wrap" align="center">
            <Ring size={132} stroke={14} parts={parts.map((p) => ({value: p.value, color: p.color}))} track="rgba(255,255,255,.14)" label={parts.map((p) => `${p.value} ${p.label}`).join(', ')}>
              <span className="rv-ring-num">{active}</span>
              <span className="rv-ring-cap rv-on-hero-muted">Active</span>
            </Ring>
            <Stack gap={8} className="rv-hero-legend">
              {parts.map((p) => (
                <UnstyledButton key={p.key} component={Link} to={p.key === 'ok' ? '/portfolio' : '/portfolio?health=risk'} className="rv-hero-legend-row">
                  <i style={{background: p.color}} />
                  <b>{p.value}</b>
                  <span>{p.label}</span>
                </UnstyledButton>
              ))}
            </Stack>
          </Group>
        </div>
        <div className={`rv-brief${fromModel ? ' rv-brief--live' : ''}`}>
          <Group gap="xs" wrap="nowrap">
            <IconSparkles size={18} color="#ffb38a" />
            <Text fw={700} className="rv-on-hero" style={{flex: 1}}>
              {brief.headline}
            </Text>
            <ModeTag mode={fromModel ? 'Connected model' : 'Workspace records'} />
            {data.brief?.stale && (
              <Badge color="yellow" variant="light">
                Out of date
              </Badge>
            )}
          </Group>
          <ul className="rv-brief-lines">
            {brief.lines.map((l, i) => (
              <li key={i}>
                <span>
                  <CitedText text={l.text} /> <SourceLink source={l.source} />
                </span>
              </li>
            ))}
          </ul>
          <Group justify="space-between" gap="xs" wrap="wrap">
            <Text size="xs" className="rv-on-hero-muted">
              {fromModel && data.brief?.at ? `Written ${ago(data.brief.at)} by ${data.brief.model}.` : 'Composed from workspace records.'} Every line links to its source.
            </Text>
            <Group gap={6}>
              <Button size="xs" variant="white" color="dark" className="rv-hero-btn-ghost" leftSection={<IconMessageCircle size={14} />} onClick={() => copilot.ask('What should I do first about the items in today’s brief?')}>
                Ask a follow-up
              </Button>
              <Button
                size="xs"
                variant="white"
                color="accent"
                leftSection={<IconSparkles size={14} />}
                loading={generate.isPending}
                disabled={!data.ai.configured || !can.contributor}
                title={!data.ai.configured ? 'Connect Cloudera AI Inference in Settings to have a model write the brief' : undefined}
                onClick={() => generate.mutate(undefined)}
              >
                {fromModel ? 'Refresh brief' : 'Write with AI'}
              </Button>
            </Group>
          </Group>
        </div>
      </motion.section>

      <LiveNowCard />

      <div className="rv-kpis">
        {[
          <Kpi key="live" icon={<IconCircleCheck size={16} />} label="Live in production" value={live} unit={live === 1 ? 'use case' : 'use cases'} goodWhenUp to="/portfolio?stage=Live" />,
          <Kpi key="days" icon={<IconUsers size={16} />} label="Person-days left" value={Math.round(k.effort.balance)} unit={`of ${Math.round(k.effort.budget)}`} delta={num(d.balance)} series={s.map((x) => x.balance)} goodWhenUp to="/team" />,
          <Kpi key="overdue" icon={<IconClockExclamation size={16} />} label="Overdue actions" value={k.overdue_actions} unit="actions" delta={num(d.overdue_actions) ?? 0} series={s.map((x) => x.overdue_actions)} goodWhenUp={false} to="/portfolio" />,
          <Kpi key="deps" icon={<IconLink size={16} />} label="Open dependencies" value={k.open_dependencies} unit="open" delta={num(d.open_dependencies)} series={s.map((x) => x.open_dependencies)} goodWhenUp={false} to="/portfolio" />,
        ].map((el, i) => (
          <motion.div key={i} {...rise(i + 1)}>
            {el}
          </motion.div>
        ))}
      </div>

      <Paper className="rv-card" p="md">
        <Group justify="space-between" mb="sm" wrap="wrap">
          <Title order={4}>Delivery pipeline</Title>
          <Text size="xs" c="dimmed">
            Each dot is a use case, coloured by health. Click one to open it.
          </Text>
        </Group>
        <StageFlow stages={stages} rows={rows} />
        <HealthLegend />
      </Paper>

      <div className="rv-two">
        <Paper className="rv-card" p="md">
          <Group justify="space-between" mb="sm">
            <Title order={4}>Needs your attention</Title>
            <Text size="xs" c="dimmed">
              {data.alerts.length} item{data.alerts.length === 1 ? '' : 's'}, grouped by urgency
            </Text>
          </Group>
          <Triage alerts={data.alerts} />
        </Paper>
        <Paper className="rv-card" p="md">
          <Group justify="space-between" mb="sm">
            <Title order={4}>Next 14 days</Title>
            <Text size="xs" c="dimmed">
              {data.upcoming.filter((u) => u.overdue).length} overdue
            </Text>
          </Group>
          {data.upcoming.length === 0 ? (
            <EmptyState title="Nothing due">No target dates, actions or steps fall in the next two weeks.</EmptyState>
          ) : (
            <div className="rv-agenda">
              {data.upcoming.slice(0, 10).map((u, i) => {
                const [, m, day] = u.date.split('-').map(Number);
                const sub = u.title.match(/\(([^)]+)\)$/)?.[1] ?? (u.kind === 'target' ? 'Target delivery date' : '');
                const title = u.title.replace(/\s*\([^)]+\)$/, '').replace(/: target delivery date$/, '');
                return (
                  <div key={i} className="rv-day" data-overdue={u.overdue || undefined}>
                    <div className="rv-day-date">
                      <b>{day}</b>
                      <span>{MONTHS[m - 1]}</span>
                    </div>
                    <div style={{minWidth: 0}}>
                      <Anchor component={Link} to={`/use-cases/${u.use_case_id}`} className="rv-day-link" lineClamp={2}>
                        {title}
                      </Anchor>
                      <Text size="xs" c="dimmed">
                        {u.overdue ? 'Overdue · ' : ''}
                        {sub}
                      </Text>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Paper>
      </div>
    </Stack>
  );
}
