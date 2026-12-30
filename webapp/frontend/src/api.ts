export type RunMode = 'dfom_full' | 'dfom_bound' | 'dfom_idx' | 'dfom_seq' | 'netgap';

export interface DatasetInfo {
  id: string;
  name: string;
  source: 'sample' | 'scale' | 'upload';
  num_sequences: number;
  total_symbols: number;
  max_seq_len: number;
  alphabet: string[];
  suggested_util: string;
}

export interface MineRequest {
  dataset_id: string;
  threshold_mode?: 'minau' | 'topk';
  minau?: number | null;
  k?: number | null;
  mingap: number;
  maxgap: number;
  mode: RunMode;
  engine?: 'topk_au' | 'hanp_orig';
  util: string;
}

export interface PatternResult {
  rank: number;
  motif: string;
  au: number;
  au_display: number;
  support: number;
  length: number;
}

export interface MiningSummary {
  mode: string;
  util: string;
  tau: number;
  total_ms: number;
  wall_ms: number;
  internal_ms: number;
  read_ms: number;
  index_ms: number;
  intersect_ms: number;
  peak_ram_mb: number;
  peak_ws_mb: number;
  peak_commit_mb: number;
  cli_ram_mb?: number | null;
  cli_command: string;
  cands: number;
  pruned_global: number;
  pruned_seq: number;
  early_stops: number;
  seq_calls: number;
  pos_checks: number;
  returned: number;
}

export interface MiningConfig {
  dataset_id: string;
  file: string;
  mingap: number;
  maxgap: number;
  threshold_mode: 'minau' | 'topk';
  minau: number | null;
  k: number | null;
  engine: string;
  mode: string;
  util: string;
  max_util: number;
  num_sequences: number;
  max_seq_len: number;
}

export interface MineResponse {
  config: MiningConfig;
  summary: MiningSummary;
  patterns: PatternResult[];
}

export interface TraceRequest {
  dataset_id: string;
  motif: string;
  mingap: number;
  maxgap: number;
  util: string;
  seq_index: number;
  max_nodes: number;
  focus_pos: number;
  focus_occ: number;
}

export interface SequenceSupportInfo {
  seq_index: number;
  length: number;
  support: number;
}

export interface NettreeNode {
  id: string;
  level: number;
  index: number;
  pos: number;
  char: string;
  used: boolean;
  is_counted: boolean;
  occ_index: number;
}

export interface NettreeEdge {
  source: string;
  target: string;
  gap: number;
  is_counted: boolean;
  occ_index: number;
}

export interface MotifOccurrence {
  occ_index: number;
  positions: number[];
  node_ids: string[];
  symbols: string[];
  gaps: number[];
}

export interface TraceResponse {
  dataset_id: string;
  motif: string;
  mingap: number;
  maxgap: number;
  seq_index: number;
  sequence_length: number;
  num_sequences: number;
  sequence: string;
  support: number;
  total_support: number;
  total_nodes: number;
  total_edges: number;
  shown_nodes: number;
  shown_edges: number;
  truncated: boolean;
  max_nodes: number;
  focus_pos: number;
  focus_occ: number;
  sequence_supports: SequenceSupportInfo[];
  nodes: NettreeNode[];
  edges: NettreeEdge[];
  total_occurrences: number;
  occurrences: MotifOccurrence[];
}

export interface BenchmarkRow {
  dataset: string;
  gap: string;
  k: number | null;
  minau: number | null;
  param_label: string;
  mode: string;
  total_ms: number;
  peak_ram_mb: number | null;
  index_ms: number;
  intersect_ms: number;
  cands: number;
  pruned_global: number;
  pruned_seq: number;
  early_stops: number;
  seq_calls: number;
  pos_checks: number;
}

export interface BenchmarkSummaryResponse {
  filename: string;
  rows: BenchmarkRow[];
  datasets: string[];
  gaps: string[];
  ks: number[];
  params: string[];
  modes: string[];
  has_repeats: boolean;
  has_ram_data: boolean;
  missing_ram_rows: number;
}

export interface AlgorithmInfo {
  id: string;
  name: string;
  binary: string;
  mode: string | null;
  category: 'AU' | 'Support';
  threshold_type: 'minsup' | 'topk';
  description: string;
  available: boolean;
}

export interface CompareRequest {
  dataset_id: string;
  threshold_mode?: 'minau' | 'topk';
  minau?: number | null;
  k: number;
  mingap: number;
  maxgap: number;
  util: string;
  algorithms: string[];
  repeats: number;
  warmup?: number;
  minsup_override?: number | null;
  timeout_sec?: number;
}

export interface MetricStats {
  median: number;
  q1: number;
  q3: number;
  iqr: number;
  min: number;
  max: number;
}

export interface CompareRunSample {
  run_index: number;
  is_warmup?: boolean;
  wall_ms: number;
  internal_ms: number;
  peak_ws_mb: number;
  peak_commit_mb: number;
  cli_ram_mb?: number | null;
  patterns: number;
  candidates: number;
  result_sha256?: string;
}

export interface CompareAlgorithmResult {
  id: string;
  name: string;
  binary: string;
  category: 'AU' | 'Support';
  status: 'ok' | 'skipped' | 'timeout' | 'error';
  note: string;
  threshold_used: string;
  cli_command?: string;
  repeats: number;
  warmup_runs?: number;
  wall_ms: MetricStats | null;
  internal_ms: MetricStats | null;
  peak_ws_mb: MetricStats | null;
  peak_commit_mb: MetricStats | null;
  cli_ram_mb?: MetricStats | null;
  patterns_returned: number;
  candidates: number;
  runs: CompareRunSample[];
}

export interface CompareResponse {
  dataset: DatasetInfo;
  threshold_mode?: 'minau' | 'topk';
  minau_used?: number | null;
  k: number;
  mingap: number;
  maxgap: number;
  util: string;
  repeats: number;
  warmup?: number;
  derived_tau: number | null;
  minsup_used: number | null;
  results: CompareAlgorithmResult[];
}

export interface VerifyRequest {
  dataset_id: string;
  threshold_mode: 'minau' | 'topk';
  minau?: number | null;
  k?: number | null;
  mingap: number;
  maxgap: number;
  util: string;
  algorithms?: string[];
  target_modes?: string[];
}

export interface VerifyDiffItem {
  motif: string;
  status: 'match' | 'value_mismatch' | 'missing_in_target' | 'extra_in_target';
  gt_rank: number | null;
  target_rank: number | null;
  gt_au: number | null;
  target_au: number | null;
  au_diff: number | null;
  gt_support: number | null;
  target_support: number | null;
}

export interface VerifyModeReport {
  mode: string;
  label: string;
  status: 'pass' | 'fail' | 'skipped' | 'error';
  exact_match: boolean;
  order_match: boolean;
  gt_count: number;
  target_count: number;
  matched_count: number;
  missing_count: number;
  extra_count: number;
  value_mismatch_count: number;
  max_au_diff: number;
  gt_sha256: string;
  target_sha256: string;
  total_ms: number;
  wall_ms: number;
  internal_ms: number;
  peak_ws_mb: number;
  peak_commit_mb: number;
  cli_ram_mb?: number | null;
  cli_command: string;
  note: string;
  diffs: VerifyDiffItem[];
}

export interface VerifyResponse {
  dataset: DatasetInfo;
  threshold_mode: 'minau' | 'topk';
  minau_used: number | null;
  k_used: number | null;
  mingap: number;
  maxgap: number;
  util: string;
  ground_truth_engine: string;
  ground_truth_count: number;
  ground_truth_sha256: string;
  ground_truth_ms: number;
  ground_truth_wall_ms: number;
  ground_truth_internal_ms: number;
  ground_truth_peak_ws_mb: number;
  ground_truth_peak_commit_mb: number;
  ground_truth_cli_ram_mb?: number | null;
  ground_truth_cli_command: string;
  all_passed: boolean;
  reports: VerifyModeReport[];
}

export interface StabilityRequest {
  dataset_id: string;
  threshold_mode: 'minau' | 'topk';
  minau?: number | null;
  k?: number | null;
  mingap: number;
  maxgap: number;
  util: string;
  algorithms: string[];
  repeats: number;
  warmup: number;
  timeout_sec?: number;
}

export interface ExtendedStats {
  n: number;
  min: number;
  q1: number;
  median: number;
  mean: number;
  q3: number;
  iqr: number;
  p95: number;
  max: number;
  stddev: number;
  cv_pct: number;
}

export interface StabilityRunRow {
  run_index: number;
  is_warmup: boolean;
  status: string;
  wall_ms: number;
  internal_ms: number;
  peak_ws_mb: number;
  peak_commit_mb: number;
  cli_ram_mb?: number | null;
  patterns: number;
  candidates: number;
  result_sha256: string;
}

export interface StabilityAlgoSummary {
  id: string;
  name: string;
  binary: string;
  category: 'AU' | 'Support';
  status: 'ok' | 'skipped' | 'timeout' | 'error';
  note: string;
  threshold_used: string;
  cli_command?: string;
  measured_runs: number;
  warmup_runs: number;
  unique_hashes: number;
  deterministic: boolean;
  wall_ms: ExtendedStats | null;
  internal_ms: ExtendedStats | null;
  peak_ws_mb: ExtendedStats | null;
  peak_commit_mb: ExtendedStats | null;
  cli_ram_mb?: ExtendedStats | null;
  runs: StabilityRunRow[];
}

export interface StabilityResponse {
  dataset: DatasetInfo;
  threshold_mode: 'minau' | 'topk';
  minau_used: number | null;
  k_used: number | null;
  mingap: number;
  maxgap: number;
  util: string;
  repeats: number;
  warmup: number;
  timestamp: string;
  results: StabilityAlgoSummary[];
}

const API_BASE = import.meta.env.VITE_API_BASE ?? '';

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) msg = String(body.detail);
    } catch {
      const text = await res.text();
      if (text) msg = text;
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export async function getHealth(): Promise<{
  status: string;
  miner_exe: string;
  datasets_count: number;
  default_benchmark_available: boolean;
}> {
  const res = await fetch(`${API_BASE}/api/health`);
  return handleJson(res);
}

export async function getDatasets(): Promise<DatasetInfo[]> {
  const res = await fetch(`${API_BASE}/api/datasets`);
  return handleJson(res);
}

export async function uploadDataset(file: File): Promise<DatasetInfo> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch(`${API_BASE}/api/upload`, {
    method: 'POST',
    body: form,
  });
  return handleJson(res);
}

export async function runMining(req: MineRequest): Promise<MineResponse> {
  const res = await fetch(`${API_BASE}/api/mine`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  });
  return handleJson(res);
}

export async function runTrace(req: TraceRequest): Promise<TraceResponse> {
  const res = await fetch(`${API_BASE}/api/trace`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  });
  return handleJson(res);
}

export async function getDefaultBenchmark(): Promise<BenchmarkSummaryResponse> {
  const res = await fetch(`${API_BASE}/api/benchmark/default`);
  return handleJson(res);
}

export async function getTnospBenchmark(): Promise<BenchmarkSummaryResponse> {
  const res = await fetch(`${API_BASE}/api/benchmark/tnosp`);
  return handleJson(res);
}

export async function uploadBenchmarkCsv(file: File): Promise<BenchmarkSummaryResponse> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch(`${API_BASE}/api/benchmark/upload`, {
    method: 'POST',
    body: form,
  });
  return handleJson(res);
}

export async function getAlgorithms(): Promise<AlgorithmInfo[]> {
  const res = await fetch(`${API_BASE}/api/algorithms`);
  return handleJson(res);
}

export async function runComparison(req: CompareRequest): Promise<CompareResponse> {
  const res = await fetch(`${API_BASE}/api/compare`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  });
  return handleJson(res);
}

export async function runVerify(req: VerifyRequest): Promise<VerifyResponse> {
  const res = await fetch(`${API_BASE}/api/verify`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  });
  return handleJson(res);
}

export async function runPaperEx5Verify(): Promise<VerifyResponse> {
  const res = await fetch(`${API_BASE}/api/verify/paper-ex5`, { method: 'POST' });
  return handleJson(res);
}

export async function runStability(req: StabilityRequest): Promise<StabilityResponse> {
  const res = await fetch(`${API_BASE}/api/stability`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  });
  return handleJson(res);
}

export async function downloadStabilityExcel(data: StabilityResponse): Promise<void> {
  const res = await fetch(`${API_BASE}/api/stability/export-xlsx`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    throw new Error(`Xuất Excel thất bại (HTTP ${res.status})`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  const dsName = data.dataset.name.replace(/[^a-zA-Z0-9._-]+/g, '_');
  a.download = `hanp_stability_${dsName}.xlsx`;
  a.click();
  URL.revokeObjectURL(url);
}

export interface StreamEventBase {
  type: string;
  message?: string;
  [key: string]: unknown;
}

async function streamNdjson(
  path: string,
  payload: unknown,
  onEvent: (ev: StreamEventBase) => void
): Promise<void> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
  const reader = res.body?.getReader();
  if (!reader) {
    throw new Error('Trình duyệt không hỗ trợ ReadableStream');
  }
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let nlIdx = buffer.indexOf('\n');
    while (nlIdx !== -1) {
      const line = buffer.slice(0, nlIdx).trim();
      buffer = buffer.slice(nlIdx + 1);
      if (line) {
        const parsed = JSON.parse(line) as StreamEventBase;
        if (parsed.type === 'error') {
          throw new Error(String(parsed.message ?? 'Streaming error'));
        }
        onEvent(parsed);
      }
      nlIdx = buffer.indexOf('\n');
    }
  }
  const tail = buffer.trim();
  if (tail) {
    const parsed = JSON.parse(tail) as StreamEventBase;
    if (parsed.type === 'error') {
      throw new Error(String(parsed.message ?? 'Streaming error'));
    }
    onEvent(parsed);
  }
}

export function streamComparison(req: CompareRequest, onEvent: (ev: StreamEventBase) => void): Promise<void> {
  return streamNdjson('/api/compare/stream', req, onEvent);
}

export function streamVerify(req: VerifyRequest, onEvent: (ev: StreamEventBase) => void): Promise<void> {
  return streamNdjson('/api/verify/stream', req, onEvent);
}

export function streamStability(req: StabilityRequest, onEvent: (ev: StreamEventBase) => void): Promise<void> {
  return streamNdjson('/api/stability/stream', req, onEvent);
}
