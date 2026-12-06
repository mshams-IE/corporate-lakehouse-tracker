/**
 * Optional live monitoring add-on. Every piece of it renders nothing unless the server reports it as
 * switched on (Settings → General, or TRACKER_LIVE_MONITORING), so the app is unchanged while it is off.
 */
import {useQuery} from '@tanstack/react-query';
import {get} from '../api';

export type LiveStatus = 'ok' | 'warn' | 'fail' | 'idle';

export interface LiveCaseRow {
  id: string;
  name: string;
  stage: string;
  state: string;
  status: LiveStatus;
  n_assets: number;
  headline: string;
  spark: number[];
  stages?: Record<string, {status: LiveStatus; n: number}>;
}

export interface LiveAlert {
  case_id: string;
  case_name: string;
  severity: 'fail' | 'warn';
  asset: string;
  kind: string;
  message: string;
  since: number | null;
}

export interface LiveService {
  id: string;
  name: string;
  kind: string;
  status: LiveStatus;
  health: string;
  detail: string;
}

export interface LiveSummary {
  enabled: true;
  mode: string;
  cases: LiveCaseRow[];
  stages: string[];
  alerts: LiveAlert[];
  services: LiveService[];
  collectors: {name: string; ok: number; last_run: number | null; error: string}[];
  totals: {cases: number; assets: number; ok: number; warn: number; fail: number; idle: number; throughput: number};
}

export interface LiveAsset {
  id: string;
  kind: string;
  kind_label: string;
  name: string;
  stage: string;
  status: LiveStatus;
  service: string;
  owner: string;
  updated: number;
  metrics: Record<string, number | string | null>;
  attrs: Record<string, string | number | null>;
  line: string;
}

export interface LiveLink {
  kind: string;
  pattern: string;
}

/** What the flow, history, diagnosis and events need: a use case's linked pipelines, or one pipeline. */
export interface LiveView {
  status: LiveStatus | null;
  assets: LiveAsset[];
  edges: {src: string; dst: string}[];
  stages: string[];
  series: {ts: number; throughput: number; lag: number; errors: number}[];
  events: {id: number; ts: number; severity: string; asset_id: string | null; message: string}[];
  kpis: {label: string; value: string; tone: LiveStatus}[];
  diagnosis: {status: LiveStatus | null; title: string; lines: string[]};
  link_kinds: Record<string, string>;
  mode: string;
}

export interface LiveCase extends LiveView {
  id: string;
  links: LiveLink[];
  links_saved: boolean;
}

const REFRESH = 30_000;

/** True only when the server has live monitoring switched on. */
export interface LiveSwitchState {
  enabled: boolean;
  mode: 'demo' | 'live' | 'live+demo' | null;
  source: 'env' | 'settings';
  env_default: boolean;
}

export function useLiveStatus() {
  return useQuery({
    queryKey: ['live-status'],
    queryFn: () => get<LiveSwitchState>('/api/monitor/status'),
    staleTime: 60_000,
    retry: false,
  });
}

export function useLiveEnabled(): boolean {
  return !!useLiveStatus().data?.enabled;
}

export function useLiveSummary() {
  const enabled = useLiveEnabled();
  return useQuery({queryKey: ['live-summary'], queryFn: () => get<LiveSummary>('/api/monitor/summary'), enabled, refetchInterval: REFRESH, retry: false});
}

export function useLiveCase(id: string, enabled: boolean) {
  return useQuery({queryKey: ['live-case', id], queryFn: () => get<LiveCase>(`/api/monitor/use-cases/${id}`), enabled, refetchInterval: REFRESH, retry: false});
}

export const STATUS_LABEL: Record<LiveStatus, string> = {ok: 'Healthy', warn: 'Degraded', fail: 'Failing', idle: 'Idle'};
export const LIVE_LABEL: Record<LiveStatus, string> = {ok: 'Live · healthy', warn: 'Live · degraded', fail: 'Live · failing', idle: 'Live · idle'};
export const STATUS_VAR: Record<LiveStatus, string> = {ok: 'var(--rv-ok)', warn: 'var(--rv-review)', fail: 'var(--rv-blocked)', idle: 'var(--rv-hold)'};

export function fmtNum(v: number): string {
  if (v >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
  if (v >= 1e3) return `${(v / 1e3).toFixed(1)}k`;
  return v >= 10 || Number.isInteger(v) ? String(Math.round(v)) : v.toFixed(2);
}

export function agoSec(ts: number | null | undefined, now = Date.now() / 1000): string {
  if (!ts) return '';
  const s = Math.max(0, now - ts);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  const h = Math.floor(s / 3600);
  const m = Math.round((s % 3600) / 60);
  return `${h} h${m ? ` ${m} min` : ''} ago`;
}
