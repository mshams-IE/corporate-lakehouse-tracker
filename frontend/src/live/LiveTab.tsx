import {ActionIcon, Button, Group, Modal, Paper, Select, Stack, Text, TextInput, Title, UnstyledButton} from '@mantine/core';
import {IconMessageCircle, IconPlayerPause, IconPlayerPlay, IconPlus, IconTrash} from '@tabler/icons-react';
import {useQuery} from '@tanstack/react-query';
import {useEffect, useMemo, useRef, useState, type ReactNode} from 'react';
import {get, put} from '../api';
import {ErrorBox, Loading} from '../components/ui';
import {useCopilot} from '../lib/copilot';
import {useAction, useCan} from '../lib/hooks';
import {StatusChip} from './LiveBits';
import {agoSec, fmtNum, STATUS_LABEL, STATUS_VAR, useLiveCase, type LiveAsset, type LiveCase, type LiveLink, type LiveStatus, type LiveView} from './live';

const LETTER: Record<string, string> = {nifi_flow: 'N', kafka_topic: 'K', ssb_job: 'F', flink_job: 'F', spark_app: 'S', yarn_app: 'Y', oozie_workflow: 'O', airflow_dag: 'A', table: 'T', impala_query: 'I', hive_query: 'H'};
const STAGE_LABEL: Record<string, string> = {orchestrate: 'Orchestrate', ingest: 'Ingest', stream: 'Stream', process: 'Process', store: 'Store', serve: 'Serve'};

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

function edgeStatus(a: LiveAsset | undefined, b: LiveAsset | undefined): LiveStatus {
  if (!a || !b) return 'idle';
  if (a.status === 'fail' || b.status === 'fail') return 'fail';
  if (a.status === 'idle' || b.status === 'idle') return 'idle';
  if (b.status === 'warn') return 'warn';
  return 'ok';
}

/** The use case's pipeline as a flow: one column per stage, data moving along the links. */
export function Flow({data, selected, onSelect}: {data: Pick<LiveView, 'assets' | 'edges' | 'stages'>; selected: string | null; onSelect: (id: string) => void}) {
  const [wrap, width] = useWidth<HTMLDivElement>();
  const svgRef = useRef<SVGSVGElement>(null);
  const W = Math.max(860, width);
  const cols = data.stages.filter((s) => data.assets.some((a) => a.stage === s));
  const byCol = cols.map((s) => data.assets.filter((a) => a.stage === s));
  const rows = Math.max(1, ...byCol.map((c) => c.length));
  const cw = (W - 40) / Math.max(1, cols.length);
  const nw = Math.min(200, cw - 30);
  const nh = 64;
  const rh = 96;
  const H = 70 + rows * rh;
  const pos = new Map<string, {x: number; y: number}>();
  byCol.forEach((list, ci) => list.forEach((a, ri) => pos.set(a.id, {x: 20 + cw * ci + (cw - nw) / 2, y: 58 + ri * rh + (rows - list.length) * (rh / 2)})));
  const byId = new Map(data.assets.map((a) => [a.id, a]));
  const edges = data.edges.filter((e) => pos.has(e.src) && pos.has(e.dst));
  const key = `${W}|${data.assets.map((a) => a.id + a.status).join(',')}`;

  useEffect(() => {
    const svg = svgRef.current;
    if (!svg || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
    const g = svg.querySelector('g.lv-parts');
    if (!g) return;
    g.replaceChildren();
    const parts: {p: SVGPathElement; len: number; o: number; slow: boolean; c: SVGCircleElement}[] = [];
    svg.querySelectorAll<SVGPathElement>('path[data-flow]').forEach((p) => {
      const st = p.dataset.flow;
      if (st === 'fail' || st === 'idle') return;
      const len = p.getTotalLength();
      const n = Math.max(3, Math.round(len / 42));
      for (let j = 0; j < n; j++) {
        const c = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        c.setAttribute('r', '3.4');
        c.setAttribute('fill', st === 'warn' ? 'var(--rv-review)' : 'var(--rv-brand)');
        g.appendChild(c);
        parts.push({p, len, o: j / n, slow: st === 'warn', c});
      }
    });
    let raf = 0;
    let last = performance.now();
    const tick = (ts: number) => {
      const dt = Math.min(50, ts - last) / 1000;
      last = ts;
      for (const q of parts) {
        q.o = (q.o + dt * 0.16 * (q.slow ? 0.45 : 1)) % 1;
        const o = q.slow ? 1 - (1 - q.o) ** 2.2 : q.o;
        const pt = q.p.getPointAtLength(o * q.len);
        q.c.setAttribute('cx', String(pt.x));
        q.c.setAttribute('cy', String(pt.y));
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [key]);

  return (
    <div className="lv-flowwrap" ref={wrap}>
      <div className="lv-flow" style={{width: W}}>
        <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} height={H} role="img" aria-label="Live data flow">
          {cols.map((s, i) => (
            <g key={s}>
              <text x={20 + cw * i + cw / 2} y={30} textAnchor="middle" fontSize={13} fontWeight={600} fill="var(--mantine-color-dimmed)">
                {STAGE_LABEL[s] ?? s}
              </text>
              {i < cols.length - 1 && <line x1={20 + cw * (i + 1)} x2={20 + cw * (i + 1)} y1={44} y2={H - 10} stroke="var(--cc-border-subtle)" strokeDasharray="3 5" />}
            </g>
          ))}
          {edges.map((e, i) => {
            const a = pos.get(e.src)!;
            const b = pos.get(e.dst)!;
            const st = edgeStatus(byId.get(e.src), byId.get(e.dst));
            let d: string;
            if (b.x > a.x + 1) {
              const x1 = a.x + nw;
              const y1 = a.y + nh / 2;
              const y2 = b.y + nh / 2;
              d = `M${x1},${y1} C${x1 + 50},${y1} ${b.x - 50},${y2} ${b.x},${y2}`;
            } else {
              const down = b.y > a.y;
              const ya = a.y + (down ? nh : 0);
              const yb = b.y + (down ? 0 : nh);
              d = `M${a.x + nw / 2},${ya} C${a.x + nw / 2},${(ya + yb) / 2} ${b.x + nw / 2},${(ya + yb) / 2} ${b.x + nw / 2},${yb}`;
            }
            return <path key={i} d={d} data-flow={st} fill="none" stroke={STATUS_VAR[st]} strokeOpacity={st === 'ok' ? 0.4 : 0.7} strokeWidth={3} strokeDasharray={st === 'fail' || st === 'idle' ? '6 6' : undefined} />;
          })}
          <g className="lv-parts" />
          {data.assets.map((a) => {
            const p = pos.get(a.id);
            if (!p) return null;
            const sel = a.id === selected;
            const tw = nw - 56;
            const max = Math.floor(tw / 7.1);
            const name = a.name.length > max ? `${a.name.slice(0, max - 1)}…` : a.name;
            return (
              <g
                key={a.id}
                className="lv-node"
                tabIndex={0}
                role="button"
                aria-label={`${a.kind_label} ${a.name}, ${STATUS_LABEL[a.status]}${a.line ? `, ${a.line}` : ''}`}
                onClick={() => onSelect(a.id)}
                onKeyDown={(ev) => {
                  if (ev.key === 'Enter' || ev.key === ' ') {
                    ev.preventDefault();
                    onSelect(a.id);
                  }
                }}
              >
                <title>{`${a.kind_label}: ${a.name}`}</title>
                {a.status !== 'ok' && a.status !== 'idle' && (
                  <rect x={p.x - 5} y={p.y - 5} width={nw + 10} height={nh + 10} rx={17} fill={STATUS_VAR[a.status]} opacity={0.18}>
                    <animate attributeName="opacity" values=".3;.06;.3" dur={a.status === 'fail' ? '1s' : '2s'} repeatCount="indefinite" />
                  </rect>
                )}
                <rect className="lv-box" x={p.x} y={p.y} width={nw} height={nh} rx={13} fill="var(--cc-surface-elevated)" stroke={sel ? 'var(--rv-brand)' : 'var(--cc-border-subtle)'} strokeWidth={sel ? 2.5 : 1} />
                <rect x={p.x + 12} y={p.y + 16} width={30} height={30} rx={9} fill="var(--rv-tint, rgba(85,85,249,.1))" />
                <text x={p.x + 27} y={p.y + 36} textAnchor="middle" fontSize={13} fontWeight={800} fill="var(--rv-brand)">
                  {LETTER[a.kind] ?? '•'}
                </text>
                <text x={p.x + 52} y={p.y + 28} fontSize={13} fontWeight={600} fill="var(--mantine-color-text)">
                  {name}
                </text>
                <text x={p.x + 52} y={p.y + 46} fontSize={12} fill={a.status === 'ok' || a.status === 'idle' ? 'var(--mantine-color-dimmed)' : STATUS_VAR[a.status]}>
                  {(a.line || STATUS_LABEL[a.status]).slice(0, max + 4)}
                </text>
                <circle cx={p.x + nw - 11} cy={p.y + 11} r={4.5} fill={STATUS_VAR[a.status]} />
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
}

/** Throughput and lag over the last hours, with a replay cursor. */
export function History({series}: {series: LiveView['series']}) {
  const [wrap, W] = useWidth<HTMLDivElement>();
  const [idx, setIdx] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const n = series.length;
  const at = idx ?? n - 1;
  useEffect(() => {
    if (!playing) return;
    const t = window.setInterval(() => {
      setIdx((i) => {
        const next = (i ?? 0) + Math.max(1, Math.round(n / 120));
        if (next >= n - 1) {
          setPlaying(false);
          return null;
        }
        return next;
      });
    }, 80);
    return () => window.clearInterval(t);
  }, [playing, n]);
  if (n < 2) return null;
  const H = 200;
  const m = {l: 46, r: 46, t: 12, b: 24};
  const maxT = Math.max(...series.map((p) => p.throughput || 0), 1) * 1.1;
  const maxL = Math.max(...series.map((p) => p.lag || 0), 1) * 1.1;
  const t0 = series[0].ts;
  const t1 = series[n - 1].ts;
  const X = (ts: number) => m.l + ((ts - t0) / Math.max(1, t1 - t0)) * (Math.max(W, 300) - m.l - m.r);
  const YT = (v: number) => m.t + (1 - v / maxT) * (H - m.t - m.b);
  const YL = (v: number) => m.t + (1 - v / maxL) * (H - m.t - m.b);
  const lineT = series.map((p) => `${X(p.ts).toFixed(1)},${YT(p.throughput || 0).toFixed(1)}`).join(' L');
  const areaL = `M${X(t0)},${H - m.b} L${series.map((p) => `${X(p.ts).toFixed(1)},${YL(p.lag || 0).toFixed(1)}`).join(' L')} L${X(t1)},${H - m.b}Z`;
  const cur = series[at];
  const hoursBack = (t1 - t0) / 3600;
  const ticks = [0, 0.5, 1].map((f) => t0 + f * (t1 - t0));
  const lagRising = n > 30 && (series[n - 1].lag || 0) > 3 * ((series[n - 31].lag || 0) + 1);
  return (
    <Paper className="rv-card" p="md">
      <Group justify="space-between" mb={6} wrap="wrap">
        <Title order={4}>{lagRising ? 'Processing is falling behind' : 'Throughput and lag'}</Title>
        <Group gap="md">
          <Text size="xs" c="var(--rv-brand)" fw={600}>
            ● Throughput /s
          </Text>
          <Text size="xs" c="var(--rv-review)" fw={600}>
            ■ Lag (msgs)
          </Text>
        </Group>
      </Group>
      <div className="lv-chart" ref={wrap}>
        {W > 0 && (
          <svg viewBox={`0 0 ${W} ${H}`} aria-label={`Throughput and lag over the last ${hoursBack.toFixed(0)} hours`}>
            {[0.5, 1].map((f) => (
              <g key={f}>
                <line x1={m.l} x2={W - m.r} y1={YT(maxT * f / 1.1)} y2={YT(maxT * f / 1.1)} stroke="var(--cc-border-subtle)" />
                <text x={m.l - 6} y={YT(maxT * f / 1.1) + 4} textAnchor="end">
                  {fmtNum(maxT * f / 1.1)}
                </text>
                <text x={W - m.r + 6} y={YL(maxL * f / 1.1) + 4}>{fmtNum(maxL * f / 1.1)}</text>
              </g>
            ))}
            <path d={areaL} fill="var(--rv-review)" opacity={0.16} />
            <path d={`M${lineT}`} fill="none" stroke="var(--rv-brand)" strokeWidth={2.2} />
            {ticks.map((ts, i) => (
              <text key={i} x={X(ts)} y={H - 6} textAnchor={i === 0 ? 'start' : i === 2 ? 'end' : 'middle'}>
                {i === 2 ? 'now' : `-${((t1 - ts) / 3600).toFixed(ts === t0 ? 0 : 1)} h`}
              </text>
            ))}
            <line x1={X(cur.ts)} x2={X(cur.ts)} y1={m.t} y2={H - m.b} stroke="var(--mantine-color-text)" strokeDasharray="3 3" />
            <circle cx={X(cur.ts)} cy={YT(cur.throughput || 0)} r={4.5} fill="var(--rv-brand)" stroke="var(--cc-surface-elevated)" strokeWidth={2} />
          </svg>
        )}
      </div>
      <Group gap="sm" wrap="nowrap" mt={6}>
        <ActionIcon variant="default" size="lg" aria-label={playing ? 'Pause replay' : 'Replay the last hours'} onClick={() => (playing ? setPlaying(false) : (setIdx(0), setPlaying(true)))}>
          {playing ? <IconPlayerPause size={16} /> : <IconPlayerPlay size={16} />}
        </ActionIcon>
        <input type="range" min={0} max={n - 1} value={at} aria-label="Time" onChange={(e) => (setPlaying(false), setIdx(Number(e.currentTarget.value) >= n - 1 ? null : Number(e.currentTarget.value)))} style={{flex: 1, accentColor: 'var(--rv-brand)'}} />
        <Text size="sm" fw={600} style={{whiteSpace: 'nowrap', minWidth: 150, textAlign: 'right'}}>
          {idx === null ? 'Now' : agoSec(cur.ts)} · {fmtNum(cur.throughput || 0)}/s · lag {fmtNum(cur.lag || 0)}
        </Text>
      </Group>
    </Paper>
  );
}

export function Detail({a, actions}: {a: LiveAsset; actions?: ReactNode}) {
  const metrics = Object.entries(a.metrics).filter(([, v]) => v !== null && v !== '' && typeof v !== 'object').slice(0, 6);
  const err = a.attrs.error;
  return (
    <Paper className="rv-card" p="md">
      <Text size="xs" c="dimmed">
        {a.kind_label} · {STAGE_LABEL[a.stage] ?? a.stage}
      </Text>
      <Title order={4} mt={2} mb={8} style={{overflowWrap: 'anywhere'}}>
        {a.name}
      </Title>
      <StatusChip status={a.status} />
      {a.line && (
        <Text fw={700} size="xl" mt={8}>
          {a.line}
        </Text>
      )}
      {err && (
        <Text size="sm" c="var(--rv-blocked)" mt={6}>
          {String(err)}
        </Text>
      )}
      <div style={{marginTop: 8}}>
        {metrics.map(([k, v]) => (
          <div key={k} className="lv-row">
            <Text size="sm" c="dimmed">
              {k.replace(/_/g, ' ')}
            </Text>
            <Text size="sm" fw={600}>
              {typeof v === 'number' ? fmtNum(v) : String(v)}
            </Text>
          </div>
        ))}
        {a.attrs.project && (
          <div className="lv-row">
            <Text size="sm" c="dimmed">
              project
            </Text>
            <Text size="sm" fw={600}>
              {String(a.attrs.project)}
            </Text>
          </div>
        )}
        <div className="lv-row">
          <Text size="sm" c="dimmed">
            updated
          </Text>
          <Text size="sm" fw={600}>
            {agoSec(a.updated)}
          </Text>
        </div>
      </div>
      {actions && <Group gap="xs" mt="sm">{actions}</Group>}
    </Paper>
  );
}

function LinksDialog({caseId, data, onClose}: {caseId: string; data: LiveCase; onClose: () => void}) {
  const [links, setLinks] = useState<LiveLink[]>(data.links.length ? data.links : [{kind: 'nifi_flow', pattern: ''}]);
  const [q, setQ] = useState('');
  const search = useQuery({
    queryKey: ['live-search', q],
    queryFn: () => get<{items: {kind: string; kind_label: string; pattern: string}[]}>(`/api/monitor/search?q=${encodeURIComponent(q)}`),
    enabled: q.trim().length >= 2,
  });
  const kinds = Object.entries(data.link_kinds).map(([value, label]) => ({value, label}));
  const save = useAction(() => put(`/api/monitor/use-cases/${caseId}/links`, {links: links.filter((l) => l.pattern.trim())}), {ok: 'Pipeline links saved', onDone: onClose});
  return (
    <Stack>
      <Text size="sm" c="dimmed">
        Links use names, not ids, so they keep working when pipelines are regrouped. Use * as a wildcard, for example plant.telemetry.*
      </Text>
      {links.map((l, i) => (
        <Group key={i} gap="xs" wrap="nowrap">
          <Select w={190} aria-label="Kind" data={kinds} value={l.kind} allowDeselect={false} onChange={(v) => setLinks((x) => x.map((y, j) => (j === i ? {...y, kind: v ?? 'any'} : y)))} />
          <TextInput style={{flex: 1}} aria-label="Name or pattern" placeholder="Name or pattern" value={l.pattern} maxLength={200} onChange={(e) => setLinks((x) => x.map((y, j) => (j === i ? {...y, pattern: e.currentTarget.value} : y)))} />
          <ActionIcon variant="subtle" color="gray" aria-label="Remove link" onClick={() => setLinks((x) => x.filter((_, j) => j !== i))}>
            <IconTrash size={16} />
          </ActionIcon>
        </Group>
      ))}
      <Button variant="light" size="compact-sm" leftSection={<IconPlus size={14} />} style={{alignSelf: 'flex-start'}} disabled={links.length >= 20} onClick={() => setLinks((x) => [...x, {kind: 'nifi_flow', pattern: ''}])}>
        Add link
      </Button>
      <TextInput label="Find on the cluster" placeholder="Type part of a flow, topic, job or table name" value={q} onChange={(e) => setQ(e.currentTarget.value)} />
      {(search.data?.items ?? []).map((s) => (
        <UnstyledButton key={`${s.kind}:${s.pattern}`} className="lv-row" onClick={() => setLinks((x) => [...x.filter((y) => y.pattern.trim()), {kind: s.kind, pattern: s.pattern}])}>
          <Text size="sm">{s.pattern}</Text>
          <Text size="sm" c="dimmed">
            {s.kind_label} · add
          </Text>
        </UnstyledButton>
      ))}
      <Group justify="flex-end">
        <Button variant="default" onClick={onClose}>
          Cancel
        </Button>
        <Button loading={save.isPending} onClick={() => save.mutate(undefined)}>
          Save links
        </Button>
      </Group>
    </Stack>
  );
}

/** The Live tab added after Activity on a use case page. */
/** Diagnosis, KPIs, the animated flow, history with replay, events and the selected part: shared by a use case's Live tab and a pipeline page. */
export function LiveBody({data, side, onAsset}: {data: LiveView; side?: ReactNode; onAsset?: (a: LiveAsset) => ReactNode}) {
  const [sel, setSel] = useState<string | null>(null);
  const selected = useMemo(() => {
    if (!data.assets.length) return null;
    return data.assets.find((a) => a.id === sel) ?? [...data.assets].sort((a, b) => ({fail: 0, warn: 1, ok: 2, idle: 3})[a.status] - ({fail: 0, warn: 1, ok: 2, idle: 3})[b.status])[0];
  }, [data, sel]);
  const st = data.diagnosis.status;
  const tone = st ? STATUS_VAR[st] : 'var(--rv-hold)';
  return (
    <>
      <div className="lv-diag" style={{background: `color-mix(in srgb, ${tone} 7%, var(--cc-surface-elevated))`, borderColor: `color-mix(in srgb, ${tone} 35%, transparent)`}}>
        <Group justify="space-between" mb={4}>
          <Title order={4}>{data.diagnosis.title}</Title>
          <Text size="xs" c="dimmed">
            From the monitor's own rules
          </Text>
        </Group>
        {data.diagnosis.lines.map((l, i) => (
          <Text key={i} size="sm">
            {l}
          </Text>
        ))}
      </div>

      {data.assets.length > 0 && (
        <>
          <div className="lv-kpis">
            {data.kpis.map((k) => (
              <Paper key={k.label} className="rv-card lv-kpi" p="md">
                <Text className="rv-eyebrow">{k.label}</Text>
                <b style={{color: k.tone === 'ok' ? undefined : STATUS_VAR[k.tone]}}>{k.value}</b>
              </Paper>
            ))}
          </div>
          <Flow data={data} selected={selected?.id ?? null} onSelect={setSel} />
          <div className="lv-split">
            <Stack gap="md">
              <History series={data.series} />
              <Paper className="rv-card" p="md">
                <Title order={4}>Events</Title>
                {data.events.length ? (
                  data.events.slice(0, 10).map((e) => (
                    <div key={e.id} className="lv-ev">
                      <span className="lv-dot" style={{background: e.severity === 'critical' ? 'var(--rv-blocked)' : e.severity === 'warning' ? 'var(--rv-review)' : 'var(--rv-ok)'}} />
                      <span>{e.message}</span>
                      <Text span size="xs" c="dimmed" style={{whiteSpace: 'nowrap'}}>
                        {agoSec(e.ts)}
                      </Text>
                    </div>
                  ))
                ) : (
                  <Text size="sm" c="dimmed" mt={6}>
                    No changes since the monitor started.
                  </Text>
                )}
              </Paper>
            </Stack>
            <Stack gap="md">
              {selected && <Detail a={selected} actions={onAsset?.(selected)} />}
              {side}
            </Stack>
          </div>
        </>
      )}
    </>
  );
}

export function LiveTab({caseId, caseName}: {caseId: string; caseName: string}) {
  const {data, error, isLoading} = useLiveCase(caseId, true);
  const can = useCan();
  const copilot = useCopilot();
  const [editing, setEditing] = useState(false);
  if (isLoading) return <Loading label="Reading live health" />;
  if (error || !data) return <ErrorBox error={error} />;
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap">
        <Group gap="xs">
          {data.status && <StatusChip status={data.status} />}
          <Text size="sm" c="dimmed">
            {data.assets.length ? `${data.assets.length} linked assets` : 'No pipelines linked yet'}
            {data.mode === 'demo' ? ' · demo pipelines' : ''}
          </Text>
        </Group>
        <Group gap="xs">
          {data.assets.length > 0 && (
            <Button variant="default" leftSection={<IconMessageCircle size={16} />} onClick={() => copilot.ask(`What is the live health of ${caseName}'s pipelines, and what should we do about any problem?`)}>
              Ask Monjez
            </Button>
          )}
          {can.contributor && <Button onClick={() => setEditing(true)}>Link pipelines</Button>}
        </Group>
      </Group>

      <LiveBody
        data={data}
        side={
          <Paper className="rv-card" p="md">
            <Title order={4}>Linked by</Title>
            <Text size="xs" c="dimmed" mb={6}>
              {data.links_saved ? 'Saved for this use case.' : 'Default links for the sample use case.'}
            </Text>
            {data.links.map((l, i) => (
              <div key={i} className="lv-row">
                <Text size="sm">{l.pattern}</Text>
                <Text size="sm" c="dimmed">
                  {data.link_kinds[l.kind] ?? l.kind}
                </Text>
              </div>
            ))}
          </Paper>
        }
      />

      <Modal opened={editing} onClose={() => setEditing(false)} title={`Link pipelines to ${caseName}`} size="lg">
        {editing && <LinksDialog caseId={caseId} data={data} onClose={() => setEditing(false)} />}
      </Modal>
    </Stack>
  );
}
