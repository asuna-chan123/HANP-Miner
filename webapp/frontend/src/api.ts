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
  k: number;
  mingap: number;
  maxgap: number;
  mode: RunMode;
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
  read_ms: number;
  index_ms: number;
  intersect_ms: number;
  peak_ram_mb: number;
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
  k: number;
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
  sequence_supports: SequenceSupportInfo[];
  nodes: NettreeNode[];
  edges: NettreeEdge[];
  total_occurrences: number;
  occurrences: MotifOccurrence[];
}

export interface BenchmarkRow {
  dataset: string;
  gap: string;
  k: number;
  mode: string;
  total_ms: number;
  peak_ram_mb: number;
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
  modes: string[];
  has_repeats: boolean;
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
  k: number;
  mingap: number;
  maxgap: number;
  util: string;
  algorithms: string[];
  repeats: number;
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
  wall_ms: number;
  internal_ms: number;
  peak_ws_mb: number;
  peak_commit_mb: number;
  patterns: number;
  candidates: number;
}

export interface CompareAlgorithmResult {
  id: string;
  name: string;
  binary: string;
  category: 'AU' | 'Support';
  status: 'ok' | 'skipped' | 'timeout' | 'error';
  note: string;
  threshold_used: string;
  repeats: number;
  wall_ms: MetricStats | null;
  internal_ms: MetricStats | null;
  peak_ws_mb: MetricStats | null;
  peak_commit_mb: MetricStats | null;
  patterns_returned: number;
  candidates: number;
  runs: CompareRunSample[];
}

export interface CompareResponse {
  dataset: DatasetInfo;
  k: number;
  mingap: number;
  maxgap: number;
  util: string;
  repeats: number;
  derived_tau: number | null;
  minsup_used: number | null;
  results: CompareAlgorithmResult[];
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
