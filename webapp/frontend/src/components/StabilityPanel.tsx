import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Activity, Download, FileSpreadsheet, Play } from 'lucide-react';
import {
  downloadStabilityExcel,
  getAlgorithms,
  streamStability,
  type AlgorithmInfo,
  type DatasetInfo,
  type StabilityAlgoSummary,
  type StabilityResponse,
} from '../api';
import { LiveLogPanel, type LiveLogEntry } from './LiveLogPanel';
import { downloadSvgElement } from './NettreeView';

interface StabilityPanelProps {
  datasets: DatasetInfo[];
  selectedDatasetId: string;
  onSelectDataset: (id: string) => void;
}

const SERIES_COLORS: Record<string, string> = {
  hanp_orig: '#dc2626',
  hanp_fast: '#ea580c',
  topk_au_netgap: '#d97706',
  topk_au_dfom: '#0d9488',
  topk_au_bound: '#2563eb',
  topk_au_idx: '#7c3aed',
  topk_au_seq: '#db2777',
  lowram_netgap: '#059669',
  lowram_full: '#0284c7',
  tnosp_full: '#4f46e5',
};

interface SeriesChartProps {
  title: string;
  subtitle: string;
  unit: string;
  results: StabilityAlgoSummary[];
  metric: 'wall' | 'internal' | 'ws' | 'commit';
  filePrefix: string;
}

const StabilitySeriesChart: React.FC<SeriesChartProps> = ({
  title,
  subtitle,
  unit,
  results,
  metric,
  filePrefix,
}) => {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const okResults = useMemo(() => results.filter((r) => r.status === 'ok' && r.measured_runs > 0), [results]);

  const getValue = (run: StabilityAlgoSummary['runs'][number]) => {
    if (metric === 'wall') return run.wall_ms;
    if (metric === 'internal') return run.internal_ms;
    if (metric === 'ws') return run.peak_ws_mb;
    return run.peak_commit_mb;
  };

  const maxRuns = useMemo(
    () => Math.max(2, ...okResults.map((r) => r.runs.filter((x) => !x.is_warmup).length)),
    [okResults]
  );

  const { minY, maxY } = useMemo(() => {
    let lo = Infinity;
    let hi = 0;
    for (const r of okResults) {
      for (const run of r.runs) {
        if (run.is_warmup) continue;
        const v = getValue(run);
        if (v < lo) lo = v;
        if (v > hi) hi = v;
      }
    }
    if (!Number.isFinite(lo)) return { minY: 0, maxY: 1 };
    const pad = Math.max((hi - lo) * 0.15, hi * 0.08, 0.05);
    return { minY: Math.max(0, lo - pad), maxY: hi + pad };
  }, [okResults, metric]);

  const padLeft = 68;
  const padRight = 24;
  const padTop = 54;
  const padBottom = 46;
  const chartW = 720;
  const chartH = 240;
  const svgW = padLeft + chartW + padRight;
  const svgH = padTop + chartH + padBottom;

  const xPos = (runIdx1Based: number) => {
    if (maxRuns <= 1) return padLeft + chartW / 2;
    return padLeft + ((runIdx1Based - 1) / (maxRuns - 1)) * chartW;
  };
  const yPos = (val: number) => {
    const span = Math.max(1e-6, maxY - minY);
    const frac = (val - minY) / span;
    return padTop + chartH - Math.max(0, Math.min(1, frac)) * chartH;
  };

  const yTicks = Array.from({ length: 5 }, (_, i) => minY + ((maxY - minY) * i) / 4);

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h3 className="card-title">{title}</h3>
          <div style={{ fontSize: 12, color: 'var(--text-soft)' }}>{subtitle}</div>
        </div>
        <div style={{ display: 'flex', gap: 6 }}>
          <button type="button" className="btn btn-sm" disabled={okResults.length === 0} onClick={() => downloadSvgElement(svgRef.current, filePrefix, false)}>
            <Download size={14} /> SVG
          </button>
          <button type="button" className="btn btn-sm" disabled={okResults.length === 0} onClick={() => downloadSvgElement(svgRef.current, filePrefix, true)}>
            <Download size={14} /> PNG
          </button>
        </div>
      </div>

      <div className="card-body">
        {okResults.length === 0 ? (
          <div style={{ padding: 28, textAlign: 'center', color: 'var(--text-soft)', fontSize: 13 }}>
            Chưa có dữ liệu chạy lặp.
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <svg ref={svgRef} viewBox={`0 0 ${svgW} ${svgH}`} style={{ width: '100%', minWidth: 640, height: 'auto', display: 'block' }}>
              <text x={padLeft} y={20} fontSize={13} fontWeight={700} fill="#0f172a">
                {title} ({unit})
              </text>

              {okResults.map((r, idx) => (
                <g key={r.id} transform={`translate(${padLeft + idx * 145}, 30)`}>
                  <line x1={0} y1={6} x2={14} y2={6} stroke={SERIES_COLORS[r.id] ?? '#2563eb'} strokeWidth={2.5} />
                  <text x={18} y={10} fontSize={11} fontWeight={600} fill="#334155">
                    {r.name}
                  </text>
                </g>
              ))}

              {yTicks.map((tv, i) => {
                const y = yPos(tv);
                return (
                  <g key={i}>
                    <line x1={padLeft} y1={y} x2={padLeft + chartW} y2={y} stroke="#e2e8f0" strokeDasharray="3 3" />
                    <text x={padLeft - 8} y={y + 4} textAnchor="end" fontSize={10} fill="#64748b" fontFamily="monospace">
                      {tv >= 100 ? tv.toFixed(0) : tv.toFixed(2)}
                    </text>
                  </g>
                );
              })}

              {Array.from({ length: maxRuns }, (_, i) => i + 1).map((rn) => {
                const step = maxRuns > 15 ? Math.ceil(maxRuns / 10) : 1;
                if (rn !== 1 && rn !== maxRuns && rn % step !== 0) return null;
                return (
                  <text key={rn} x={xPos(rn)} y={padTop + chartH + 18} textAnchor="middle" fontSize={10} fill="#64748b" fontFamily="monospace">
                    #{rn}
                  </text>
                );
              })}

              <line x1={padLeft} y1={padTop} x2={padLeft} y2={padTop + chartH} stroke="#94a3b8" />
              <line x1={padLeft} y1={padTop + chartH} x2={padLeft + chartW} y2={padTop + chartH} stroke="#94a3b8" />

              {okResults.map((r) => {
                const measured = r.runs.filter((x) => !x.is_warmup);
                const color = SERIES_COLORS[r.id] ?? '#2563eb';
                const pts = measured.map((run) => `${xPos(run.run_index)},${yPos(getValue(run))}`).join(' ');
                const stat =
                  metric === 'wall' ? r.wall_ms : metric === 'internal' ? r.internal_ms : metric === 'ws' ? r.peak_ws_mb : r.peak_commit_mb;

                return (
                  <g key={r.id}>
                    {stat && (
                      <>
                        <rect
                          x={padLeft}
                          y={yPos(stat.q3)}
                          width={chartW}
                          height={Math.max(1, yPos(stat.q1) - yPos(stat.q3))}
                          fill={color}
                          fillOpacity={0.08}
                        />
                        <line
                          x1={padLeft}
                          y1={yPos(stat.median)}
                          x2={padLeft + chartW}
                          y2={yPos(stat.median)}
                          stroke={color}
                          strokeOpacity={0.45}
                          strokeDasharray="4 4"
                        />
                      </>
                    )}
                    <polyline fill="none" stroke={color} strokeWidth={2.2} points={pts} />
                    {measured.map((run) => (
                      <circle key={run.run_index} cx={xPos(run.run_index)} cy={yPos(getValue(run))} r={3.4} fill={color}>
                        <title>{`${r.name} · Lần #${run.run_index}: ${getValue(run).toFixed(3)} ${unit}`}</title>
                      </circle>
                    ))}
                  </g>
                );
              })}
            </svg>
          </div>
        )}
      </div>
    </div>
  );
};

export const StabilityPanel: React.FC<StabilityPanelProps> = ({
  datasets,
  selectedDatasetId,
  onSelectDataset,
}) => {
  const [algorithms, setAlgorithms] = useState<AlgorithmInfo[]>([]);
  const [selectedAlgos, setSelectedAlgos] = useState<string[]>([
    'hanp_orig',
    'topk_au_netgap',
    'topk_au_dfom',
  ]);
  const [thresholdMode, setThresholdMode] = useState<'minau' | 'topk'>('minau');
  const [minau, setMinau] = useState<number>(2500);
  const [k, setK] = useState<number>(20);
  const [mingap, setMingap] = useState<number>(0);
  const [maxgap, setMaxgap] = useState<number>(3);
  const [util, setUtil] = useState<string>('dna');
  const [repeats, setRepeats] = useState<number>(10);
  const [warmup, setWarmup] = useState<number>(1);
  const [timeMetric, setTimeMetric] = useState<'wall' | 'internal'>('wall');
  const [ramMetric, setRamMetric] = useState<'ws' | 'commit'>('ws');

  const [isRunning, setIsRunning] = useState(false);
  const [currentStatus, setCurrentStatus] = useState('');
  const [logs, setLogs] = useState<LiveLogEntry[]>([]);
  const [isExporting, setIsExporting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [stabRes, setStabRes] = useState<StabilityResponse | null>(null);

  useEffect(() => {
    getAlgorithms()
      .then((list) => setAlgorithms(list))
      .catch(() => setAlgorithms([]));
  }, []);

  const handleDatasetChange = (id: string) => {
    onSelectDataset(id);
    const ds = datasets.find((d) => d.id === id);
    if (ds) setUtil(ds.suggested_util);
  };

  const toggleAlgo = (id: string) => {
    setSelectedAlgos((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const pushLog = (text: string, kind: LiveLogEntry['kind'] = 'info') => {
    const t = new Date().toTimeString().slice(0, 8);
    setLogs((prev) => [...prev, { time: t, text, kind }]);
  };

  const upsertSummary = (summary: StabilityAlgoSummary) => {
    setStabRes((prev) => {
      if (!prev) return prev;
      const idx = prev.results.findIndex((r) => r.id === summary.id);
      const next =
        idx >= 0
          ? prev.results.map((r, i) => (i === idx ? summary : r))
          : [...prev.results, summary];
      return { ...prev, results: next };
    });
  };

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedDatasetId || selectedAlgos.length === 0) return;
    setIsRunning(true);
    setErrorMsg(null);
    setLogs([]);
    setStabRes(null);
    setCurrentStatus('Đang chuẩn bị chạy lặp tuần tự...');

    try {
      await streamStability(
        {
          dataset_id: selectedDatasetId,
          threshold_mode: thresholdMode,
          minau: thresholdMode === 'minau' ? Math.max(0.001, Number(minau) || 1) : null,
          k: thresholdMode === 'topk' ? Math.max(1, Number(k) || 1) : null,
          mingap: Math.max(0, Number(mingap) || 0),
          maxgap: Math.max(Number(mingap) || 0, Number(maxgap) || 0),
          util: util.trim() || 'dna',
          algorithms: selectedAlgos,
          repeats: Math.max(2, Math.min(50, Number(repeats) || 10)),
          warmup: Math.max(0, Math.min(5, Number(warmup) || 0)),
        },
        (ev) => {
          if (ev.type === 'log') {
            pushLog(String(ev.message ?? ''), 'info');
          } else if (ev.type === 'init') {
            pushLog(String(ev.message ?? ''), 'info');
            setStabRes({
              dataset: ev.dataset as DatasetInfo,
              threshold_mode: ev.threshold_mode as 'minau' | 'topk',
              minau_used: (ev.minau_used as number | null) ?? null,
              k_used: (ev.k_used as number | null) ?? null,
              mingap: Number(ev.mingap),
              maxgap: Number(ev.maxgap),
              util: String(ev.util),
              repeats: Number(ev.repeats),
              warmup: Number(ev.warmup),
              timestamp: String(ev.timestamp),
              results: [],
            });
          } else if (ev.type === 'running') {
            setCurrentStatus(String(ev.message ?? 'Đang chạy...'));
          } else if (ev.type === 'run_done') {
            pushLog(String(ev.message ?? ''), 'ok');
            upsertSummary(ev.partial_summary as StabilityAlgoSummary);
          } else if (ev.type === 'algo_done') {
            const sum = ev.summary as StabilityAlgoSummary;
            upsertSummary(sum);
            pushLog(
              String(ev.message ?? sum.note),
              sum.status === 'ok' ? 'ok' : sum.status === 'skipped' ? 'info' : 'err'
            );
          } else if (ev.type === 'done') {
            setStabRes(ev.result as StabilityResponse);
            pushLog(String(ev.message ?? 'Hoàn tất'), 'ok');
          }
        }
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Lỗi chạy kiểm tra độ ổn định';
      setErrorMsg(msg);
      pushLog(msg, 'err');
    } finally {
      setIsRunning(false);
      setCurrentStatus('');
    }
  };

  const handleExportExcel = async () => {
    if (!stabRes) return;
    setIsExporting(true);
    setErrorMsg(null);
    try {
      await downloadStabilityExcel(stabRes);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Xuất Excel thất bại');
    } finally {
      setIsExporting(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <section className="card">
        <div className="card-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <h2 className="card-title">
              <Activity size={16} color="#2563eb" />
              Kiểm tra độ ổn định (chạy lặp N lần) & Xuất Excel (.xlsx)
            </h2>
            <div className="nav-tabs" style={{ padding: 2 }}>
              <button
                type="button"
                className={`nav-tab ${thresholdMode === 'minau' ? 'active' : ''}`}
                style={{ padding: '4px 10px', fontSize: 12 }}
                onClick={() => setThresholdMode('minau')}
              >
                Ngưỡng MinAU
              </button>
              <button
                type="button"
                className={`nav-tab ${thresholdMode === 'topk' ? 'active' : ''}`}
                style={{ padding: '4px 10px', fontSize: 12 }}
                onClick={() => setThresholdMode('topk')}
              >
                Top-K (k)
              </button>
            </div>
          </div>

          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setSelectedAlgos(['hanp_orig', 'hanp_fast', 'topk_au_netgap', 'topk_au_dfom', 'lowram_netgap', 'lowram_full'])}
            >
              Gốc vs Top-K AU vs LowRAM
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setSelectedAlgos(algorithms.filter((a) => a.available).map((a) => a.id))}
            >
              Chọn tất cả
            </button>
            <button
              type="button"
              className="btn btn-sm btn-primary"
              disabled={!stabRes || isExporting}
              onClick={handleExportExcel}
            >
              <FileSpreadsheet size={14} />
              {isExporting ? 'Đang tạo Excel...' : 'Xuất file Excel (.xlsx)'}
            </button>
          </div>
        </div>

        <form className="card-body" onSubmit={handleRun} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1.7fr 0.7fr 0.6fr 0.6fr 0.9fr 0.7fr 0.7fr auto', gap: 10, alignItems: 'end' }}>
            <div>
              <label className="field-label">Dữ liệu chuỗi</label>
              <select className="select" value={selectedDatasetId} onChange={(e) => handleDatasetChange(e.target.value)}>
                {datasets.map((ds) => (
                  <option key={ds.id} value={ds.id}>
                    [{ds.source === 'upload' ? 'Tải lên' : ds.source === 'scale' ? 'Scale' : 'Mẫu'}] {ds.name} ({ds.num_sequences} seq, {ds.total_symbols.toLocaleString()} sym)
                  </option>
                ))}
              </select>
            </div>

            {thresholdMode === 'minau' ? (
              <div>
                <label className="field-label">MinAU</label>
                <input type="number" step="any" className="input" min={0.001} value={minau} onChange={(e) => setMinau(Number(e.target.value))} />
              </div>
            ) : (
              <div>
                <label className="field-label">Top-K (k)</label>
                <input type="number" className="input" min={1} max={5000} value={k} onChange={(e) => setK(Number(e.target.value))} />
              </div>
            )}

            <div>
              <label className="field-label">MinGap</label>
              <input type="number" className="input" min={0} value={mingap} onChange={(e) => setMingap(Number(e.target.value))} />
            </div>
            <div>
              <label className="field-label">MaxGap</label>
              <input type="number" className="input" min={mingap} value={maxgap} onChange={(e) => setMaxgap(Number(e.target.value))} />
            </div>
            <div>
              <label className="field-label">Trọng số</label>
              <input type="text" className="input mono" value={util} onChange={(e) => setUtil(e.target.value)} />
            </div>
            <div>
              <label className="field-label">Số lần lặp (2–50)</label>
              <input type="number" className="input" min={2} max={50} value={repeats} onChange={(e) => setRepeats(Number(e.target.value))} />
            </div>
            <div>
              <label className="field-label">Warmup (0–5)</label>
              <input type="number" className="input" min={0} max={5} value={warmup} onChange={(e) => setWarmup(Number(e.target.value))} />
            </div>
            <div>
              <button type="submit" className="btn btn-primary" disabled={isRunning || selectedAlgos.length === 0} style={{ height: 35 }}>
                <Play size={15} />
                {isRunning ? `Đang chạy ${repeats} lần...` : 'Chạy kiểm tra'}
              </button>
            </div>
          </div>

          <div>
            <span className="field-label">Chọn các thuật toán cần kiểm tra độ ổn định</span>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 8 }}>
              {algorithms.map((a) => {
                const checked = selectedAlgos.includes(a.id);
                return (
                  <label
                    key={a.id}
                    style={{
                      display: 'flex',
                      alignItems: 'flex-start',
                      gap: 8,
                      padding: '8px 10px',
                      borderRadius: 8,
                      border: `1px solid ${checked ? 'var(--primary)' : 'var(--border)'}`,
                      background: checked ? 'var(--primary-soft)' : 'var(--surface)',
                      cursor: a.available ? 'pointer' : 'not-allowed',
                      opacity: a.available ? 1 : 0.5,
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      disabled={!a.available}
                      onChange={() => toggleAlgo(a.id)}
                      style={{ marginTop: 3 }}
                    />
                    <div style={{ fontSize: 12 }}>
                      <div style={{ fontWeight: 700, display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                        <span style={{ color: SERIES_COLORS[a.id] ?? 'var(--text)' }}>{a.name}</span>
                        <span className={`badge ${a.category === 'AU' ? 'badge-amber' : 'badge-teal'}`}>
                          {a.category}
                        </span>
                      </div>
                      <div style={{ color: 'var(--text-soft)', fontSize: 11, marginTop: 2 }}>{a.description}</div>
                    </div>
                  </label>
                );
              })}
            </div>
          </div>
        </form>
      </section>

      <LiveLogPanel isRunning={isRunning} currentStatus={currentStatus} logs={logs} />

      {errorMsg && <div className="error-banner">{errorMsg}</div>}

      {stabRes && (
        <>
          <section className="card">
            <div className="card-header">
              <h3 className="card-title">
                Thống kê độ ổn định ({stabRes.repeats} lần đo chính thức, {stabRes.warmup} warmup) — {stabRes.dataset.name}
              </h3>
              <span className="badge mono">{stabRes.timestamp}</span>
            </div>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Thuật toán</th>
                    <th>Trạng thái</th>
                    <th>Ngưỡng</th>
                    <th>Tính nhất quán (SHA-256)</th>
                    <th style={{ textAlign: 'right' }}>Wall Median (ms)</th>
                    <th style={{ textAlign: 'right' }}>CLI Internal (ms)</th>
                    <th style={{ textAlign: 'right' }}>IQR (ms)</th>
                    <th style={{ textAlign: 'right' }}>CV (%)</th>
                    <th style={{ textAlign: 'right' }}>Peak WS (MB)</th>
                    <th style={{ textAlign: 'right' }}>Peak Commit (MB)</th>
                    <th>Ghi chú / Lệnh CLI</th>
                  </tr>
                </thead>
                <tbody>
                  {stabRes.results.map((r) => {
                    const st = timeMetric === 'wall' ? r.wall_ms : r.internal_ms;
                    return (
                      <tr key={r.id}>
                        <td style={{ fontWeight: 700, color: SERIES_COLORS[r.id] ?? 'var(--text)' }}>{r.name}</td>
                        <td><span className={`badge ${r.status === 'ok' ? 'badge-teal' : 'badge-amber'}`}>{r.status}</span></td>
                        <td className="mono">{r.threshold_used || '—'}</td>
                        <td>
                          {r.status === 'ok' ? (
                            <span className="badge" style={{ background: r.deterministic ? '#dcfce7' : '#fee2e2', color: r.deterministic ? '#166534' : '#991b1b' }}>
                              {r.deterministic ? `100% ổn định (${r.unique_hashes} hash)` : `Không ổn định (${r.unique_hashes} hash)`}
                            </span>
                          ) : (
                            <span style={{ fontSize: 12, color: 'var(--text-soft)' }}>{r.note}</span>
                          )}
                        </td>
                        <td className="mono" style={{ textAlign: 'right', fontWeight: timeMetric === 'wall' ? 700 : 500 }}>
                          {r.wall_ms ? r.wall_ms.median.toFixed(3) : '—'}
                        </td>
                        <td className="mono" style={{ textAlign: 'right', fontWeight: timeMetric === 'internal' ? 700 : 500 }}>
                          {r.internal_ms ? r.internal_ms.median.toFixed(3) : '—'}
                        </td>
                        <td className="mono" style={{ textAlign: 'right' }}>{st ? st.iqr.toFixed(3) : '—'}</td>
                        <td className="mono" style={{ textAlign: 'right', fontWeight: 700 }}>{st ? `${st.cv_pct.toFixed(2)}%` : '—'}</td>
                        <td className="mono" style={{ textAlign: 'right' }}>
                          {r.peak_ws_mb ? `${r.peak_ws_mb.median.toFixed(3)} (±${r.peak_ws_mb.iqr.toFixed(2)})` : '—'}
                          {r.cli_ram_mb ? (
                            <div style={{ fontSize: 10, color: 'var(--text-soft)' }}>
                              CLI: {r.cli_ram_mb.median.toFixed(3)}
                            </div>
                          ) : null}
                        </td>
                        <td className="mono" style={{ textAlign: 'right' }}>
                          {r.peak_commit_mb ? `${r.peak_commit_mb.median.toFixed(3)} (±${r.peak_commit_mb.iqr.toFixed(2)})` : '—'}
                        </td>
                        <td style={{ fontSize: 11, color: 'var(--text-soft)', maxWidth: 260 }}>
                          <div>{r.note}</div>
                          {r.cli_command && (
                            <div className="mono" style={{ fontSize: 10, color: '#64748b', marginTop: 2, wordBreak: 'break-all' }}>
                              CLI: {r.cli_command}
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'center', fontSize: 12, fontWeight: 600 }}>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              Biểu đồ thời gian:
              <select className="select" style={{ width: 'auto', padding: '4px 8px', fontSize: 12 }} value={timeMetric} onChange={(e) => setTimeMetric(e.target.value as 'wall' | 'internal')}>
                <option value="wall">Wall-clock (ms)</option>
                <option value="internal">Internal C++ (ms)</option>
              </select>
            </label>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              Biểu đồ RAM:
              <select className="select" style={{ width: 'auto', padding: '4px 8px', fontSize: 12 }} value={ramMetric} onChange={(e) => setRamMetric(e.target.value as 'ws' | 'commit')}>
                <option value="ws">Peak Working Set (MB)</option>
                <option value="commit">Peak Commit RAM (MB)</option>
              </select>
            </label>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(480px, 1fr))', gap: 16 }}>
            <StabilitySeriesChart
              title={`Biến động thời gian qua ${stabRes.repeats} lần chạy (${timeMetric === 'wall' ? 'Wall-clock' : 'Internal C++'})`}
              subtitle="Đường nét đứt là Median, vùng tô mờ là khoảng tứ phân vị Q1–Q3"
              unit="ms"
              results={stabRes.results}
              metric={timeMetric}
              filePrefix={`stability_time_${stabRes.dataset.name}`}
            />
            <StabilitySeriesChart
              title={`Biến động RAM qua ${stabRes.repeats} lần chạy (${ramMetric === 'ws' ? 'Peak Working Set' : 'Peak Commit'})`}
              subtitle="Đo bằng Win32 GetProcessMemoryInfo trên từng lần thực thi"
              unit="MB"
              results={stabRes.results}
              metric={ramMetric}
              filePrefix={`stability_ram_${stabRes.dataset.name}`}
            />
          </div>

          <section className="card">
            <div className="card-header">
              <h3 className="card-title">Nhật ký chi tiết từng lần chạy</h3>
              <button type="button" className="btn btn-sm" onClick={handleExportExcel} disabled={isExporting}>
                <FileSpreadsheet size={14} /> Xuất toàn bộ ra Excel (.xlsx)
              </button>
            </div>
            <div className="table-scroll" style={{ maxHeight: 340 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Thuật toán</th>
                    <th style={{ textAlign: 'right' }}>Lần</th>
                    <th>Loại</th>
                    <th style={{ textAlign: 'right' }}>Wall (ms)</th>
                    <th style={{ textAlign: 'right' }}>Internal (ms)</th>
                    <th style={{ textAlign: 'right' }}>Peak WS (MB)</th>
                    <th style={{ textAlign: 'right' }}>Peak Commit (MB)</th>
                    <th style={{ textAlign: 'right' }}>Mẫu</th>
                    <th>SHA-256</th>
                  </tr>
                </thead>
                <tbody>
                  {stabRes.results.flatMap((r) =>
                    r.runs.map((run) => (
                      <tr key={`${r.id}-${run.is_warmup ? 'w' : 'm'}-${run.run_index}`} style={{ opacity: run.is_warmup ? 0.6 : 1 }}>
                        <td style={{ fontWeight: 600 }}>{r.name}</td>
                        <td className="mono" style={{ textAlign: 'right' }}>#{run.run_index}</td>
                        <td><span className="badge">{run.is_warmup ? 'Warmup' : 'Đo'}</span></td>
                        <td className="mono" style={{ textAlign: 'right' }}>{run.wall_ms.toFixed(3)}</td>
                        <td className="mono" style={{ textAlign: 'right' }}>{run.internal_ms.toFixed(3)}</td>
                        <td className="mono" style={{ textAlign: 'right' }}>{run.peak_ws_mb.toFixed(3)}</td>
                        <td className="mono" style={{ textAlign: 'right' }}>{run.peak_commit_mb.toFixed(3)}</td>
                        <td className="mono" style={{ textAlign: 'right' }}>{run.patterns}</td>
                        <td className="mono" style={{ fontSize: 11, color: 'var(--text-soft)' }}>{run.result_sha256}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
};
