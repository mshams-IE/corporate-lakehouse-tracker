/** Live cluster pages: Cluster Monitor's own views (overview, pipelines, jobs, events, data sources). */
import {keepPreviousData, useQuery} from '@tanstack/react-query';
import {get} from '../api';
import {useLiveEnabled, type LiveAsset, type LiveService, type LiveStatus, type LiveView} from './live';

const REFRESH = 15_000;

export interface Paged<T> {
  total: number;
  page: number;
  size: number;
  items: T[];
}

export interface ClusterEvent {
  id: number;
  ts: number;
  severity: 'critical' | 'warning' | 'recovered' | string;
  asset_id: string | null;
  pipeline_id: string | null;
  pipeline?: string | null;
  message: string;
  source: string;
}

export interface Collector {
  name: string;
  ok: number;
  last_run: number | null;
  duration_ms: number | null;
  items: number | null;
  error: string | null;
  every_s: number | null;
}

export interface Overview {
  ts: number;
  mode: string;
  demo: {size: string; loaded_at: number} | null;
  pipelines: {total: number; fail: number; warn: number; ok: number; idle: number};
  throughput: number;
  max_lag: number;
  throughput_series: [number, number][];
  kinds: {kind: string; label: string; total: number; fail: number; warn: number; ok: number; idle: number}[];
  services: (LiveService & {source: string})[];
  events: ClusterEvent[];
  collectors: Collector[];
}

export interface PipelineRow {
  id: string;
  name: string;
  status: LiveStatus;
  source: string;
  n_assets: number;
  n_fail: number;
  n_warn: number;
  throughput: number;
  lag: number;
  errors: number;
  kinds: Record<string, number>;
  services: string[];
  owner: string | null;
  updated: number;
  spark: number[];
}

export interface PipelineView extends LiveView {
  pipeline: PipelineRow;
  linked_cases: {id: string; name: string}[];
  truncated: boolean;
}

export interface JobRow extends LiveAsset {
  pipeline_id: string | null;
  pipeline: string | null;
  started: number | null;
  source: string;
}

export interface AssetDetail extends JobRow {
  events: {id: number; ts: number; severity: string; message: string}[];
  upstream: {id: string}[];
  downstream: {id: string}[];
}

export interface Connection {
  id: string;
  service: string;
  name: string;
  url: string;
  auth: string;
  user: string | null;
  smm_url: string;
  ca_file: string | null;
  enabled: boolean;
  has_secret: boolean;
  origin: 'app' | 'environment';
  collector: string;
}

export interface SourcesView {
  mode: string;
  demo: {size: string; loaded_at: number} | null;
  usecase_demo: boolean;
  counts: Record<string, number>;
  collectors: Collector[];
  configured: string[];
  endpoints: Record<string, string>;
  demo_sizes: string[];
  connections: Connection[];
  environment: Connection[];
  problems: string[];
  services: Record<string, string>;
}

export const KIND_LABEL: Record<string, string> = {
  nifi_flow: 'NiFi flow',
  kafka_topic: 'Kafka topic',
  ssb_job: 'SSB job',
  flink_job: 'Flink job',
  spark_app: 'Spark app',
  yarn_app: 'YARN app',
  oozie_workflow: 'Oozie workflow',
  airflow_dag: 'Airflow DAG',
  table: 'Table',
  impala_query: 'Impala query',
  hive_query: 'Hive query',
};

export const MODE_LABEL: Record<string, string> = {demo: 'Demo data', live: 'Live from your cluster', 'live+demo': 'Live from your cluster, plus demo data'};

function qs(params: Record<string, string | number | undefined | null>): string {
  const u = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => v !== undefined && v !== null && v !== '' && u.set(k, String(v)));
  const s = u.toString();
  return s ? `?${s}` : '';
}

export function useClusterQuery<T>(key: string, path: string, params: Record<string, string | number | undefined | null> = {}, refetch = REFRESH) {
  const enabled = useLiveEnabled();
  const url = path + qs(params);
  return useQuery({queryKey: ['live-cluster', key, url], queryFn: () => get<T>(url), enabled, refetchInterval: refetch, retry: false, placeholderData: keepPreviousData});
}
