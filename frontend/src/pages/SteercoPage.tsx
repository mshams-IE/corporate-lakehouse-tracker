import {Button, Group, Paper, Stack, Text, Title} from '@mantine/core';
import {IconArrowLeft, IconArrowRight, IconMaximize} from '@tabler/icons-react';
import {useQuery} from '@tanstack/react-query';
import {useCallback, useEffect, useRef, useState, type ReactNode} from 'react';
import {Link} from 'react-router-dom';
import {get} from '../api';
import {HEALTH_LABEL, HEALTH_VAR, HealthChip, healthClass, healthCounts, Ring, StageFlow, type HealthClass} from '../components/Revamp';
import {EmptyState, ErrorBox, Loading, PageHeader} from '../components/ui';
import {fmtDate, pct} from '../lib/format';
import {usePortfolio} from '../lib/hooks';
import {useReducedMotion} from '../lib/motion';
import type {TodayData} from '../types';

function Slide({kicker, right, children}: {kicker: string; right: string; children: ReactNode}) {
  return (
    <Paper className="rv-card rv-slide" component="article">
      <Group justify="space-between">
        <Text className="rv-eyebrow">{kicker}</Text>
        <Text className="rv-eyebrow">{right}</Text>
      </Group>
      {children}
    </Paper>
  );
}

/** Presentation built live from the portfolio: summary, pipeline, decisions, then one slide per active use case. */
export function SteercoPage() {
  const portfolio = usePortfolio();
  const today = useQuery({queryKey: ['today'], queryFn: () => get<TodayData>('/api/today')});
  const reduced = useReducedMotion();
  const deck = useRef<HTMLDivElement>(null);
  const [current, setCurrent] = useState(0);

  const slideCount = () => deck.current?.children.length ?? 0;
  const go = useCallback(
    (i: number) => {
      const el = deck.current;
      if (!el) return;
      const n = Math.max(0, Math.min(el.children.length - 1, i));
      const target = el.children[n] as HTMLElement;
      el.scrollTo({left: target.offsetLeft - el.offsetLeft, behavior: reduced ? 'auto' : 'smooth'});
    },
    [reduced],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLElement && /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
      if (e.key === 'ArrowRight' || e.key === 'PageDown') {
        e.preventDefault();
        go(current + 1);
      }
      if (e.key === 'ArrowLeft' || e.key === 'PageUp') {
        e.preventDefault();
        go(current - 1);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [current, go]);

  if (portfolio.isLoading || today.isLoading) return <Loading label="Building the deck" />;
  if (portfolio.error || today.error || !portfolio.data || !today.data) return <ErrorBox error={portfolio.error ?? today.error} />;

  const rows = portfolio.data.rows;
  const stages = portfolio.data.stages;
  const t = today.data;
  const k = t.kpis;
  const active = rows.filter((r) => r.state === 'Active');
  if (active.length === 0) {
    return (
      <>
        <PageHeader title="SteerCo mode" />
        <EmptyState title="Nothing to present yet">Add use cases or load demo data in Settings.</EmptyState>
      </>
    );
  }
  const counts = healthCounts(rows);
  const live = active.filter((r) => r.stage === 'Live').length;
  const decisions = t.alerts.filter((a) => a.severity === 'high');
  const ordered = [...active].sort((a, b) => stages.indexOf(b.stage) - stages.indexOf(a.stage));
  const date = fmtDate(t.today);
  const used = t.trends.series.length > 1 ? Math.round(t.trends.series[t.trends.series.length - 2].balance - t.trends.series[t.trends.series.length - 1].balance) : null;
  const classes: HealthClass[] = ['ok', 'review', 'risk', 'blocked'];

  const slides: ReactNode[] = [
    <Slide key="summary" kicker={`SteerCo · ${date}`} right="Portfolio">
      <Title order={2}>
        {active.length} active use cases, {live} live in production
      </Title>
      <div className="rv-slide-grow rv-slide-cols">
        <Group gap="xl" wrap="wrap" align="center">
          <Ring size={200} stroke={22} parts={classes.map((c) => ({value: counts[c], color: HEALTH_VAR[c]}))} track="var(--rv-tint)" label={classes.map((c) => `${counts[c]} ${HEALTH_LABEL[c]}`).join(', ')}>
            <span className="rv-ring-num" style={{fontSize: 46}}>
              {active.length}
            </span>
            <span className="rv-ring-cap" style={{color: 'var(--mantine-color-dimmed)'}}>
              Active
            </span>
          </Ring>
          <Stack gap={10}>
            {classes.map((c) => (
              <Group key={c} gap={10} wrap="nowrap">
                <span style={{width: 10, height: 10, borderRadius: 3, background: HEALTH_VAR[c]}} />
                <Text fw={700} size="lg" w={24}>
                  {counts[c]}
                </Text>
                <Text c="dimmed">{HEALTH_LABEL[c]}</Text>
              </Group>
            ))}
          </Stack>
        </Group>
        <Stack justify="center" gap="sm">
          <div className="rv-bigstat">
            <div>
              <b>{Math.round(k.effort.used)}</b>
              <span>person-days used of {Math.round(k.effort.budget)}</span>
            </div>
            <div>
              <b>{Math.round(k.effort.balance)}</b>
              <span>person-days left</span>
            </div>
            <div>
              <b>{k.overdue_actions}</b>
              <span>overdue actions</span>
            </div>
            <div>
              <b>{k.open_dependencies}</b>
              <span>open dependencies</span>
            </div>
          </div>
          {used !== null && used > 0 && (
            <Text size="sm" c="dimmed">
              {used} person-days were used in the last week.
            </Text>
          )}
        </Stack>
      </div>
    </Slide>,
    <Slide key="flow" kicker={`SteerCo · ${date}`} right="Delivery pipeline">
      <Title order={2}>Where every use case stands</Title>
      <Stack className="rv-slide-grow" justify="center">
        <StageFlow stages={stages} rows={rows} names tall />
      </Stack>
    </Slide>,
    <Slide key="decisions" kicker={`SteerCo · ${date}`} right="Decisions">
      <Title order={2}>{decisions.length ? `${decisions.length} items need a decision or an owner` : 'No decisions needed today'}</Title>
      <div className="rv-slide-grow" style={{overflowY: 'auto'}}>
        {decisions.map((a, i) => (
          <div key={a.key} className="rv-decision">
            <span className="rv-decision-no">{i + 1}</span>
            <div>
              <Text fw={600} inherit>
                {a.title}
              </Text>
              {a.detail && (
                <Text c="dimmed" size="sm">
                  {a.detail}
                </Text>
              )}
            </div>
          </div>
        ))}
      </div>
    </Slide>,
    ...ordered.map((r, i) => {
      const si = stages.indexOf(r.stage);
      const watch = healthClass(r) !== 'ok' && r.health_reasons.length > 0;
      return (
        <Slide key={r.id} kicker={`Use case ${i + 1} of ${ordered.length}`} right={r.stage}>
          <Group justify="space-between" align="flex-start" wrap="wrap">
            <Title order={2}>
              <Link to={`/use-cases/${r.id}`} style={{color: 'inherit', textDecoration: 'none'}}>
                {r.name}
              </Link>
            </Title>
            <HealthChip row={r} />
          </Group>
          <div className="rv-stepper" style={{gridTemplateColumns: `repeat(${stages.length}, minmax(60px, 1fr))`}}>
            {stages.map((s, j) => (
              <div key={s} className="rv-step" data-state={j < si ? 'done' : j === si ? 'current' : 'todo'}>
                <b>{s}</b>
              </div>
            ))}
          </div>
          <div className="rv-slide-grow rv-slide-cols">
            <Stack gap="sm">
              <Text className="rv-outcome" style={{fontSize: 'clamp(14px, 1.5vw, 19px)'}}>
                {r.summary}
              </Text>
              {r.next_milestone && (
                <Text c="dimmed">
                  <b style={{color: 'var(--mantine-color-text)'}}>Next:</b> {r.next_milestone}
                </Text>
              )}
              {watch && (
                <Text size="sm" c="dimmed">
                  <b style={{color: 'var(--rv-review)'}}>Watch:</b> {r.health_reasons.join('; ')}
                </Text>
              )}
            </Stack>
            <div className="rv-bigstat">
              <div>
                <span>Delivery lead</span>
                <b style={{fontSize: 'clamp(15px, 1.6vw, 20px)'}}>{r.owner_name || 'Not assigned'}</b>
              </div>
              <div>
                <span>{r.date_type || 'Target'} date</span>
                <b style={{fontSize: 'clamp(15px, 1.6vw, 20px)'}}>{r.target_date ? fmtDate(r.target_date) : 'Not set'}</b>
              </div>
              <div>
                <span>Checklist</span>
                <b>{pct(r.progress_done, r.progress_total)}%</b>
              </div>
              <div>
                <span>In stage</span>
                <b>
                  {r.days_in_stage}d{r.sla_days ? ` / ${r.sla_days}d` : ''}
                </b>
              </div>
            </div>
          </div>
        </Slide>
      );
    }),
  ];

  const onScroll = () => {
    const el = deck.current;
    if (!el || !el.children.length) return;
    const w = (el.children[0] as HTMLElement).offsetWidth + 16;
    setCurrent(Math.round(el.scrollLeft / w));
  };

  return (
    <Stack gap="md" className="rv-page">
      <PageHeader
        title="SteerCo mode"
        subtitle="Built live from the portfolio. Use the arrow keys to move between slides."
        actions={
          <>
            <Button variant="default" onClick={() => go(current - 1)} aria-label="Previous slide" disabled={current === 0}>
              <IconArrowLeft size={16} />
            </Button>
            <Text size="sm" fw={600} w={56} ta="center">
              {current + 1} / {slides.length}
            </Text>
            <Button variant="default" onClick={() => go(current + 1)} aria-label="Next slide" disabled={current >= slideCount() - 1 && slideCount() > 0}>
              <IconArrowRight size={16} />
            </Button>
            <Button leftSection={<IconMaximize size={16} />} onClick={() => void deck.current?.requestFullscreen?.().catch(() => undefined)}>
              Present full screen
            </Button>
          </>
        }
      />
      <div className="rv-deck" ref={deck} onScroll={onScroll} tabIndex={0} aria-label="Slides">
        {slides}
      </div>
      <div className="rv-deck-dots">
        {slides.map((_, i) => (
          <button key={i} type="button" aria-label={`Slide ${i + 1}`} aria-current={i === current} onClick={() => go(i)} />
        ))}
      </div>
    </Stack>
  );
}
