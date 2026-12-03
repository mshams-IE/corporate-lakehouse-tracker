export type Role = 'Viewer' | 'Contributor' | 'Manager';
export type Health = 'On track' | 'At risk' | 'Blocked';
export type Priority = 'High' | 'Medium' | 'Low';

export interface AppState {
  user: string;
  role: Role;
  ai: AiInfo;
  budget: number;
  as_of: string;
  dev_mode: boolean;
  has_data: boolean;
  is_demo: boolean;
}

export interface AiInfo {
  endpoint: string;
  model: string;
  configured: boolean;
  embed_configured: boolean;
  token_source: string;
}

export interface PortfolioRow {
  id: string;
  name: string;
  summary: string;
  stage: string;
  state: 'Active' | 'On hold' | 'Rejected';
  priority: Priority;
  health: Health;
  health_suggested: Health;
  health_reasons: string[];
  owner_id: string | null;
  owner_name: string;
  sponsor: string;
  target_date: string | null;
  date_type: string;
  next_milestone: string;
  rank: number | null;
  days_in_stage: number;
  sla_days: number | null;
  sla_breached: boolean;
  progress_done: number;
  progress_total: number;
  open_dependencies: number;
  custom_fields: Record<string, string>;
  version: number;
  updated_at: string | null;
  created_at: string | null;
}

export interface CustomFieldDef {
  key: string;
  label: string;
  field_type: string;
}

export interface Person {
  id: string;
  name: string;
}

export interface PortfolioData {
  rows: PortfolioRow[];
  custom_fields: CustomFieldDef[];
  stages: string[];
  people: Person[];
}

export interface ChecklistItem {
  id: string;
  use_case_id: string;
  stage: string;
  title: string;
  hint: string;
  status: 'Open' | 'Done' | 'N/A';
  notes: string;
  evidence: string;
  owner_id: string | null;
  due: string | null;
  sort_order: number;
}

export interface ActionItem {
  id: string;
  use_case_id: string;
  checklist_item_id: string | null;
  name: string;
  state: string;
  owner_id: string | null;
  due: string | null;
  evidence: string;
  version: number;
}

export interface Dependency {
  id: string;
  name: string;
  owner_id: string | null;
  status: string;
  delivery_step: string;
  next_action: string;
  evidence: string;
  use_case_ids: string[];
  opened_at: string;
  version: number;
}

export interface EffortEntry {
  id: string;
  resource_id: string;
  use_case_id: string | null;
  step: string;
  week: string;
  kind: 'Actual' | 'Planned';
  days: number;
  note: string;
  opening: boolean;
  version: number;
}

export interface ActivityItem {
  id: string;
  at: string;
  who: string;
  what: string;
  reason: string;
  changes: {path: string; before: unknown; after: unknown; label?: string}[];
}

export interface UseCaseDetail {
  use_case: {
    id: string;
    name: string;
    summary: string;
    stage: string;
    state: 'Active' | 'On hold' | 'Rejected';
    state_reason: string;
    priority: Priority;
    health: Health;
    owner_id: string | null;
    sponsor: string;
    target_date: string | null;
    date_type: string;
    next_milestone: string;
    requested: string;
    offered: string;
    agreed: string;
    conditions: string;
    rank: number | null;
    custom_fields: Record<string, string>;
    has_architecture: boolean;
    version: number;
    stage_entered_at: string;
    created_at: string;
    updated_at: string;
  };
  checklist: ChecklistItem[];
  actions: ActionItem[];
  dependencies: Dependency[];
  effort: EffortEntry[];
  activity: ActivityItem[];
  gate_errors: string[];
  health_suggestion: {health: Health; reasons: string[]};
  stages: {name: string; sla_days: number | null; required_exit_fields: string[]}[];
  next_stage: string | null;
  days_in_stage: number;
  sla_days: number | null;
}

export interface Fix {
  type: string;
  use_case_id?: string;
  dependency_id?: string;
  owner_id?: string | null;
  meeting_id?: string;
  route?: string;
  to?: string;
  field?: string;
  fields?: string[];
}

export interface Alert {
  key: string;
  rule: string;
  severity: 'high' | 'medium' | 'low';
  title: string;
  detail: string;
  use_case_id: string | null;
  use_case_name: string;
  use_case_ids: string[];
  owner_id?: string | null;
  score: number;
  fix: Fix;
}

export interface BriefLine {
  text: string;
  source: string;
}

export interface Brief {
  headline: string;
  lines: BriefLine[];
  mode: string;
  at?: string | null;
  stale?: boolean;
  model?: string;
}

export interface TodayData {
  today: string;
  kpis: {
    effort: {budget: number; used: number; planned: number; balance: number; headroom: number};
    pipeline: Record<string, number>;
    active: number;
    at_risk: number;
    open_dependencies: number;
    overdue_actions: number;
    avg_days_in_stage: number;
  };
  trends: {series: {day: string; active: number; at_risk: number; balance: number; open_dependencies: number; overdue_actions: number}[]; deltas: Record<string, number | string>};
  alerts: Alert[];
  upcoming: {kind: string; date: string; title: string; use_case_id: string; overdue: boolean}[];
  brief: Brief | null;
  local_brief: Brief;
  ai: AiInfo;
}

export interface Change {
  path: string;
  before: unknown;
  after: unknown;
  label?: string;
}

export interface Preview {
  ok: boolean;
  errors: {index: number; message: string}[];
  changes: Change[];
}

export interface ActResult {
  summary: string;
  ops: Record<string, unknown>[];
  warnings: string[];
  clarification: string;
  mode: string;
  preview: Preview;
}

export interface Proposal {
  id: string;
  use_case_id: string | null;
  use_case_name: string;
  kind: string;
  title: string;
  field: string;
  before: string;
  after: string;
  quote: string;
  time?: string;
  op: Record<string, unknown> | null;
  decision: 'Pending' | 'Clarify' | 'Applied' | 'Rejected';
}

export interface Review {
  id: string;
  name: string;
  mode: string;
  at: string;
  pending: number;
  total: number;
  items: Proposal[];
  source_text?: string;
  note?: string;
}

export interface ReportSummary {
  id: string;
  name: string;
  kind: 'weekly' | 'steerco';
  scope: 'portfolio' | 'use_case';
  use_case_id: string | null;
  start: string;
  end: string;
  status: 'Draft' | 'Reviewed' | 'SteerCo';
  version: number;
  created_at: string;
}

export interface Report extends ReportSummary {
  body: string;
  refs: string[];
  data: Record<string, unknown>;
  mode?: string;
  note?: string;
}

export interface SteercoDelta {
  baseline: {id: string; name: string; end: string; snapshot_day: string | null} | null;
  moves: {id: string; name: string; from: string; to: string}[];
  health_changes: {id: string; name: string; from: string; to: string}[];
  new_cases: {id: string; name: string; stage: string}[];
  audit: {id: string; at: string; who: string; what: string; use_case_ids: string[]}[];
}

export interface Resource {
  id: string;
  name: string;
  team: string;
  role_label: string;
  capacity_per_week: number;
  version: number;
}

export interface TeamData {
  this_week: string;
  weeks: string[];
  resources: Resource[];
  cells: {resource_id: string; week: string; planned: number; actual: number}[];
  entries: (EffortEntry & {use_case_name: string})[];
  per_case: {use_case_id: string; name: string; actual: number; planned: number}[];
  burn: {week: string; actual: number; committed: number}[];
  totals: {budget: number; used: number; planned: number; balance: number; headroom: number};
}

export interface ReplanPlan {
  person: string;
  capacity: number;
  moves: {id: string; caseId: string; days: number; from: string; to: string}[];
}

export interface AdvisoryRow {
  id: string;
  title: string;
  evidence: string;
  action: string;
  caseIds: string[];
  grain?: string;
  sources?: string;
  contract?: string;
  plan?: ReplanPlan & {entryId: string; week: string};
}

export interface Advisory {
  kind: string;
  rows: AdvisoryRow[];
  model: string;
  at: string | null;
}

export interface StageConfig {
  name: string;
  sort_order: number;
  sla_days: number | null;
  required_exit_fields: string[];
  checklist_template: {title: string; hint: string}[];
}

export interface SettingsData {
  stages: StageConfig[];
  exit_field_choices: {value: string; label: string}[];
  thresholds: Record<string, number>;
  threshold_defaults: Record<string, number>;
  budget: number;
  blueprint: {name?: string; groups?: {id: string; name: string; items?: unknown[]}[]};
  members: {username: string; role: Role; email: string}[];
  managers: string[];
  ai: AiInfo;
}

export interface SavedView {
  id: string;
  name: string;
  owner: string;
  config: Record<string, unknown>;
}

export interface ArchNode {
  id: string;
  name: string;
  group: string;
  status: string;
  x?: number;
  y?: number;
  note?: string;
}

export interface ArchEdge {
  id?: string;
  from: string;
  to: string;
  label?: string;
}

export interface Architecture {
  name: string;
  status: string;
  rev: number;
  environment: string;
  nodes: ArchNode[];
  edges: ArchEdge[];
  approved_by?: string | null;
  approved_at?: string | null;
}

export interface ArchitectureData {
  architecture: Architecture;
  blueprint: {groups?: {id: string; name: string; items?: unknown[]}[]};
  revisions: {rev: number; at: string; by: string; note: string}[];
  version: number;
}

export interface PlanRow {
  row: number;
  values: Record<string, string>;
  errors: string[];
  match_id: string | null;
  match_name: string | null;
  action: 'create' | 'update' | 'unchanged';
  diffs?: {field: string; before: unknown; after: unknown}[];
}

export interface ImportPlan {
  rows: PlanRow[];
  summary: {create: number; update: number; unchanged: number; invalid: number};
  valid: boolean;
}

export interface ImportUpload {
  headers: string[];
  row_count: number;
  rows: Record<string, string>[];
  sample: Record<string, string>[];
  mapping: Record<string, string>;
  value_maps: Record<string, Record<string, string>>;
  distinct: Record<string, string[]>;
  targets: Record<string, string>;
  stages: string[];
  mode: string;
  note: string;
}

export interface ReportTemplate {
  id: string;
  name: string;
  description: string;
  kind: 'pptx' | 'xlsx';
  filename: string;
  size: number;
  slot_count: number;
  uploaded_by: string;
  created_at: string | null;
}

export interface FillSlot {
  id: string;
  kind: 'text' | 'cell' | 'table';
  where: string;
  hint?: string;
  label?: string;
  current: string;
  header?: string[];
  sample_rows?: string[][];
  slide?: number | null;
}

export interface FillItem {
  slot: string;
  text: string | null;
  rows: string[][] | null;
  sources: string[];
}

export interface FillRepeat {
  slide: number;
  cases: {use_case_id: string; name: string; items: FillItem[]}[];
}

export interface FillPreview {
  template: {id: string; name: string; kind: 'pptx' | 'xlsx'};
  mode: string;
  note: string;
  slots: FillSlot[];
  items: FillItem[];
  repeat: FillRepeat[];
  sources: string[];
}

export interface PlatformBlock {
  id: string;
  label: string;
  note: string;
  cases: string[];
  components: {name: string; cases: string[]}[];
}

export interface PlatformLayer {
  id: string;
  label: string;
  note: string;
  blocks: PlatformBlock[];
}

export type CapabilityStatus = 'In place' | 'Add' | 'Upcoming';

export interface PlatformData {
  layers: PlatformLayer[];
  governance: PlatformBlock;
  cases: {id: string; name: string; stage: string; state: string; health: string; architecture_status: string | null; blocks: string[]}[];
  mapped: number;
  capabilities: {name: string; status: CapabilityStatus}[];
  more_sources: number;
}
