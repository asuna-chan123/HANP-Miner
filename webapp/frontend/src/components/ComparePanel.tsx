import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Download, Gauge, HardDrive, Play, Timer, Zap } from 'lucide-react';
import {
  getAlgorithms,
  streamComparison,
  type AlgorithmInfo,
  type CompareAlgorithmResult,
  type CompareResponse,
  type DatasetInfo,
  type MetricStats,
} from '../api';
import { LiveLogPanel, type LiveLogEntry } from './LiveLogPanel';
import { downloadSvgElement } from './NettreeView';

interface ComparePanelProps {
  datasets: DatasetInfo[];
  selectedDatasetId: string;
  onSelectDataset: (id: string) => void;
}

const ALGO_COLORS: Record<string, string> = {
  hanp_orig: '#dc2626',
  hanp_fast: '#ea580c',
  topk_au_netgap: '#d97706',
  topk_au_dfom: '#2563eb',
  topk_au_bound: '#0284c7',
  topk_au_idx: '#4f46e5',
  topk_au_seq: '#db2777',
  tnosp_netgap: '#7c3aed',
  tnosp_full: '#6366f1',
  lowram_netgap: '#059669',
  lowram_full: '#0d9488',
};

interface BarChartProps {
  title: string;
  subtitle: string;
  unit: string;
  items: CompareAlgorithmResult[];
  getStat: (item: CompareAlgorithmResult) => MetricStats | null;
  useLogScale: boolean;
  filePrefix: string;
}

const ComparisonBarChart: React.FC<BarChartProps> = ({
  title,
  subtitle,
  unit,
  items,
  getStat,
  useLogScale,
  filePrefix,
}) => {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [hoveredId, setHoveredId] = useState<string | null>(null);

  const validItems = useMemo(
    () => items.filter((it) => it.status === 'ok' && getStat(it) !== null),
    [items, getStat]
  );

  const maxVal = useMemo(() => {
    let m = 0;
    for (const it of validItems) {
      const st = getStat(it);
      if (st && st.q3 > m) m = st.q3;
    }
    return m > 0 ? m : 1;
  }, [validItems, getStat]);

  const minVal = useMemo(() => {
    if (!useLogScale) return 0;
    let m = Infinity;
    for (const it of validItems) {
      const st = getStat(it);
      if (st && st.q1 > 0 && st.q1 < m) m = st.q1;
    }
    return Number.isFinite(m) ? Math.max(0.1, m * 0.5) : 0.1;
  }, [validItems, getStat, useLogScale]);

  const padLeft = 72;
  const padRight = 24;
  const padTop = 44;
  const padBottom = 86;
  const chartH = 230;
  const barSlot = 78;
  const chartW = Math.max(520, validItems.length * barSlot);
  const svgW = padLeft + chartW + padRight;
  const svgH = padTop + chartH + padBottom;

  const yPos = (val: number): number => {
    if (useLogScale) {
      const safe = Math.max(val, minVal);
      const loLog = Math.log10(minVal);
      const hiLog = Math.log10(maxVal * 1.18);
      const frac = hiLog > loLog ? (Math.log10(safe) - loLog) / (hiLog - loLog) : 0;
      return padTop + chartH - Math.max(0, Math.min(1, frac)) * chartH;
    }
    const frac = val / (maxVal * 1.15);
    return padTop + chartH - Math.max(0, Math.min(1, frac)) * chartH;
  };

  const ticks = useMemo(() => {
    if (useLogScale) {
      const loExp = Math.floor(Math.log10(minVal));
      const hiExp = Math.ceil(Math.log10(maxVal * 1.18));
      const out: number[] = [];
      for (let e = loExp; e <= hiExp; e++) {
        const v = Math.pow(10, e);
        if (v >= minVal * 0.85 && v <= maxVal * 1.25) out.push(v);
      }
      return out.length > 0 ? out : [minVal, maxVal];
    }
    const count = 5;
    const top = maxVal * 1.15;
    return Array.from({ length: count + 1 }, (_, i) => (top * i) / count);
  }, [maxVal, minVal, useLogScale]);

  const hovered = hoveredId ? validItems.find((x) => x.id === hoveredId) ?? null : null;
  const hoveredStat = hovered ? getStat(hovered) : null;

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h3 className="card-title">{title}</h3>
          <div style={{ fontSize: 12, color: 'var(--text-soft)' }}>{subtitle}</div>
        </div>
        <div style={{ display: 'flex', gap: 6 }}>
          <button
            type="button"
            className="btn btn-sm"
            disabled={validItems.length === 0}
            onClick={() => downloadSvgElement(svgRef.current, filePrefix, false)}
          >
            <Download size={14} /> SVG
          </button>
          <button
            type="button"
            className="btn btn-sm"
            disabled={validItems.length === 0}
            onClick={() => downloadSvgElement(svgRef.current, filePrefix, true)}
          >
            <Download size={14} /> PNG
          </button>
        </div>
      </div>

      <div className="card-body">
        {validItems.length === 0 ? (
          <div style={{ padding: 28, textAlign: 'center', color: 'var(--text-soft)', fontSize: 13 }}>
            Chưa có số liệu hợp lệ cho biểu đồ này.
          </div>
        ) : (
          <>
            <div style={{ overflowX: 'auto' }}>
              <svg
                ref={svgRef}
                viewBox={`0 0 ${svgW} ${svgH}`}
                style={{ width: '100%', minWidth: Math.min(svgW, 520), height: 'auto', display: 'block' }}
              >
                <text x={padLeft} y={22} fontSize={13} fontWeight={700} fill="#0f172a">
                  {title} ({unit})
                </text>

                {ticks.map((tv, i) => {
                  const y = yPos(tv);
                  return (
                    <g key={i}>
                      <line x1={padLeft} y1={y} x2={padLeft + chartW} y2={y} stroke="#e2e8f0" strokeDasharray="3 3" />
                      <text x={padLeft - 8} y={y + 4} textAnchor="end" fontSize={10} fill="#64748b" fontFamily="monospace">
                        {tv >= 100 ? tv.toFixed(0) : tv >= 1 ? tv.toFixed(1) : tv.toFixed(2)}
                      </text>
                    </g>
                  );
                })}
                <line x1={padLeft} y1={padTop} x2={padLeft} y2={padTop + chartH} stroke="#94a3b8" />
                <line x1={padLeft} y1={padTop + chartH} x2={padLeft + chartW} y2={padTop + chartH} stroke="#94a3b8" />

                {validItems.map((it, idx) => {
                  const st = getStat(it)!;
                  const slotW = chartW / validItems.length;
                  const barW = Math.min(44, Math.max(20, slotW * 0.52));
                  const bx = padLeft + idx * slotW + (slotW - barW) / 2;
                  const by = yPos(st.median);
                  const baseY = padTop + chartH;
                  const bh = Math.max(2, baseY - by);
                  const color = ALGO_COLORS[it.id] ?? '#2563eb';

                  return (
                    <g
                      key={it.id}
                      onMouseEnter={() => setHoveredId(it.id)}
                      onMouseLeave={() => setHoveredId(null)}
                      style={{ cursor: 'pointer' }}
                    >
                      <rect
                        x={bx}
                        y={by}
                        width={barW}
                        height={bh}
                        rx={4}
                        fill={color}
                        fillOpacity={hoveredId === it.id ? 1 : 0.88}
                      />
                      {/* Value label above bar */}
                      <text
                        x={bx + barW / 2}
                        y={Math.max(padTop + 10, by - 6)}
                        textAnchor="middle"
                        fontSize={10}
                        fontWeight={700}
                        fill="#0f172a"
                        fontFamily="monospace"
                      >
                        {st.median >= 100 ? st.median.toFixed(1) : st.median.toFixed(2)}
                      </text>

                      {/* IQR whisker when repeats >= 2 */}
                      {it.repeats >= 2 && (
                        <g stroke="#0f172a" strokeWidth={1.4}>
                          <line x1={bx + barW / 2} y1={yPos(st.q3)} x2={bx + barW / 2} y2={yPos(st.q1)} />
                          <line x1={bx + barW / 2 - 6} y1={yPos(st.q3)} x2={bx + barW / 2 + 6} y2={yPos(st.q3)} />
                          <line x1={bx + barW / 2 - 6} y1={yPos(st.q1)} x2={bx + barW / 2 + 6} y2={yPos(st.q1)} />
                        </g>
                      )}

                      <text
                        x={bx + barW / 2}
                        y={baseY + 14}
                        textAnchor="end"
                        fontSize={10}
                        fontWeight={600}
                        fill="#334155"
                        transform={`rotate(-25 ${bx + barW / 2} ${baseY + 14})`}
                      >
                        {it.name}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>

            <div style={{ marginTop: 6, minHeight: 20, fontSize: 12, color: 'var(--text-muted)' }}>
              {hovered && hoveredStat ? (
                <span className="mono">
                  <strong>{hovered.name}</strong>: Median={hoveredStat.median.toFixed(3)} {unit}
                  {hovered.repeats >= 2
                    ? ` · Q1–Q3=[${hoveredStat.q1.toFixed(3)}, ${hoveredStat.q3.toFixed(3)}] · IQR=${hoveredStat.iqr.toFixed(3)} ${unit}`
                    : ''}
                </span>
              ) : (
                <span>Di chuột lên cột để xem giá trị chi tiết{validItems.some((x) => x.repeats >= 2) ? ' và khoảng tứ phân vị IQR' : ''}.</span>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
};

export const ComparePanel: React.FC<ComparePanelProps> = ({
  datasets,
  selectedDatasetId,
  onSelectDataset,
}) => {
  const [algorithms, setAlgorithms] = useState<AlgorithmInfo[]>([]);
  const [selectedAlgos, setSelectedAlgos] = useState<string[]>([
    'hanp_orig',
    'hanp_fast',
    'topk_au_netgap',
    'topk_au_dfom',
    'tnosp_full',
    'lowram_full',
  ]);
  const [thresholdMode, setThresholdMode] = useState<'minau' | 'topk'>('topk');
  const [minau, setMinau] = useState<number>(2500);
  const [k, setK] = useState<number>(20);
  const [mingap, setMingap] = useState<number>(0);
  const [maxgap, setMaxgap] = useState<number>(3);
  const [util, setUtil] = useState<string>('dna');
  const [repeats, setRepeats] = useState<number>(3);
  const [warmup, setWarmup] = useState<number>(1);
  const [minsupOverride, setMinsupOverride] = useState<string>('');
  const [useLogTime, setUseLogTime] = useState<boolean>(false);
  const [useLogRam, setUseLogRam] = useState<boolean>(true);
  const [timeSource, setTimeSource] = useState<'wall' | 'internal'>('wall');

  const [isRunning, setIsRunning] = useState<boolean>(false);
  const [currentStatus, setCurrentStatus] = useState<string>('');
  const [logs, setLogs] = useState<LiveLogEntry[]>([]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [compareRes, setCompareRes] = useState<CompareResponse | null>(null);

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

  const upsertResult = (item: CompareAlgorithmResult) => {
    setCompareRes((prev) => {
      if (!prev) return prev;
      const idx = prev.results.findIndex((r) => r.id === item.id);
      const next =
        idx >= 0
          ? prev.results.map((r, i) => (i === idx ? item : r))
          : [...prev.results, item];
      return { ...prev, results: next };
    });
  };

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedDatasetId || selectedAlgos.length === 0) return;
    setIsRunning(true);
    setErrorMsg(null);
    setLogs([]);
    setCompareRes(null);
    setCurrentStatus('Đang chuẩn bị so sánh tuần tự...');

    try {
      const parsedMinsup = minsupOverride.trim() !== '' ? Number(minsupOverride) : null;
      await streamComparison(
        {
          dataset_id: selectedDatasetId,
          threshold_mode: thresholdMode,
          minau: thresholdMode === 'minau' ? Math.max(0.001, Number(minau) || 1) : null,
          k: Math.max(1, Number(k) || 1),
          mingap: Math.max(0, Number(mingap) || 0),
          maxgap: Math.max(Number(mingap) || 0, Number(maxgap) || 0),
          util: util.trim() || 'dna',
          algorithms: selectedAlgos,
          repeats,
          warmup: Math.max(0, Math.min(5, Number(warmup) || 0)),
          minsup_override: parsedMinsup && parsedMinsup > 0 ? parsedMinsup : null,
        },
        (ev) => {
          if (ev.type === 'log') {
            pushLog(String(ev.message ?? ''), 'info');
          } else if (ev.type === 'init') {
            pushLog(String(ev.message ?? ''), 'info');
            setCompareRes({
              dataset: ev.dataset as DatasetInfo,
              threshold_mode: (ev.threshold_mode as 'minau' | 'topk') ?? thresholdMode,
              minau_used: (ev.minau_used as number | null) ?? null,
              k: Number(ev.k),
              mingap: Number(ev.mingap),
              maxgap: Number(ev.maxgap),
              util: String(ev.util),
              repeats: Number(ev.repeats),
              warmup: Number(ev.warmup ?? warmup),
              derived_tau: (ev.derived_tau as number | null) ?? null,
              minsup_used: (ev.minsup_used as number | null) ?? null,
              results: [],
            });
          } else if (ev.type === 'running') {
            setCurrentStatus(String(ev.message ?? 'Đang chạy...'));
          } else if (ev.type === 'run_done') {
            pushLog(String(ev.message ?? ''), 'ok');
            upsertResult(ev.partial_result as CompareAlgorithmResult);
          } else if (ev.type === 'algo_done') {
            const item = ev.result as CompareAlgorithmResult;
            upsertResult(item);
            if (item.status !== 'ok') {
              pushLog(String(ev.message ?? item.note), item.status === 'skipped' ? 'info' : 'err');
            }
          } else if (ev.type === 'done') {
            setCompareRes(ev.result as CompareResponse);
            pushLog(String(ev.message ?? 'Hoàn tất'), 'ok');
          }
        }
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Lỗi chạy so sánh thuật toán';
      setErrorMsg(msg);
      pushLog(msg, 'err');
    } finally {
      setIsRunning(false);
      setCurrentStatus('');
    }
  };

  const okResults = useMemo(
    () => (compareRes ? compareRes.results.filter((r) => r.status === 'ok' && r.wall_ms) : []),
    [compareRes]
  );

  const summaryStats = useMemo(() => {
    if (okResults.length === 0) return null;
    const pickTime = (r: CompareAlgorithmResult) =>
      timeSource === 'wall' ? r.wall_ms!.median : r.internal_ms!.median;
    const positiveForFastest =
      timeSource === 'internal'
        ? okResults.filter((r) => r.internal_ms!.median > 0)
        : okResults;
    const fastPool = positiveForFastest.length > 0 ? positiveForFastest : okResults;
    const fastest = [...fastPool].sort((a, b) => pickTime(a) - pickTime(b))[0];
    const slowest = [...okResults].sort((a, b) => pickTime(b) - pickTime(a))[0];
    const lowestWs = [...okResults].sort((a, b) => (a.peak_ws_mb!.median - b.peak_ws_mb!.median))[0];
    const lowestCommit = [...okResults].sort((a, b) => (a.peak_commit_mb!.median - b.peak_commit_mb!.median))[0];
    const highestCommit = [...okResults].sort((a, b) => (b.peak_commit_mb!.median - a.peak_commit_mb!.median))[0];
    const baseline = okResults.find((r) => r.id === 'hanp_orig') ?? slowest;
    const fastVal = pickTime(fastest);
    const baseVal = pickTime(baseline);
    const speedup = fastVal > 0 ? baseVal / fastVal : 0;
    const commitRatio = highestCommit.peak_commit_mb!.median / Math.max(0.001, lowestCommit.peak_commit_mb!.median);
    return { fastest, baseline, speedup, lowestWs, lowestCommit, highestCommit, commitRatio };
  }, [okResults, timeSource]);

  const exportCsv = () => {
    if (!compareRes) return;
    const header = [
      'Algorithm', 'Binary', 'Category', 'Status', 'Threshold', 'Warmup', 'Repeats',
      'WallMedianMs', 'WallIQRMs', 'InternalMedianMs', 'InternalIQRMs',
      'PeakWorkingSetMedianMB', 'PeakWorkingSetIQRMB',
      'PeakCommitMedianMB', 'PeakCommitIQRMB',
      'PatternsReturned', 'Candidates', 'CLICommand', 'Note',
    ];
    const lines = [
      header.join(','),
      ...compareRes.results.map((r) =>
        [
          `"${r.name}"`,
          r.binary,
          r.category,
          r.status,
          `"${r.threshold_used}"`,
          r.warmup_runs ?? 0,
          r.repeats,
          r.wall_ms?.median.toFixed(3) ?? '',
          r.wall_ms?.iqr.toFixed(3) ?? '',
          r.internal_ms?.median.toFixed(3) ?? '',
          r.internal_ms?.iqr.toFixed(3) ?? '',
          r.peak_ws_mb?.median.toFixed(3) ?? '',
          r.peak_ws_mb?.iqr.toFixed(3) ?? '',
          r.peak_commit_mb?.median.toFixed(3) ?? '',
          r.peak_commit_mb?.iqr.toFixed(3) ?? '',
          r.patterns_returned,
          r.candidates,
          `"${(r.cli_command ?? '').replace(/"/g, '""')}"`,
          `"${r.note.replace(/"/g, '""')}"`,
        ].join(',')
      ),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `hanp_algo_compare_${compareRes.dataset.name}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <section className="card">
        <div className="card-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <h2 className="card-title">
              <Gauge size={16} color="#2563eb" />
              So sánh trực tiếp tốc độ & RAM giữa các thuật toán C++
            </h2>
            <div className="nav-tabs" style={{ padding: 2 }}>
              <button
                type="button"
                className={`nav-tab ${thresholdMode === 'topk' ? 'active' : ''}`}
                style={{ padding: '4px 10px', fontSize: 12 }}
                onClick={() => setThresholdMode('topk')}
              >
                Top-K (k)
              </button>
              <button
                type="button"
                className={`nav-tab ${thresholdMode === 'minau' ? 'active' : ''}`}
                style={{ padding: '4px 10px', fontSize: 12 }}
                onClick={() => setThresholdMode('minau')}
              >
                Ngưỡng MinAU
              </button>
            </div>
            <span className="badge badge-primary">Win32 GetProcessMemoryInfo (WS & Commit)</span>
          </div>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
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
              onClick={() => setSelectedAlgos(['hanp_orig', 'tnosp_netgap', 'lowram_netgap', 'tnosp_full', 'lowram_full'])}
            >
              Gốc vs TNOSP vs LowRAM
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setSelectedAlgos(algorithms.filter((a) => a.available).map((a) => a.id))}
            >
              Chọn tất cả
            </button>
          </div>
        </div>

        <form className="card-body" onSubmit={handleRun} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1.6fr 0.65fr 0.55fr 0.55fr 0.8fr 0.65fr 0.6fr 0.75fr auto', gap: 10, alignItems: 'end' }}>
            <div>
              <label className="field-label">Dữ liệu chuỗi</label>
              <select
                className="select"
                value={selectedDatasetId}
                onChange={(e) => handleDatasetChange(e.target.value)}
              >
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
              <label className="field-label">Trọng số (--util)</label>
              <input type="text" className="input mono" value={util} onChange={(e) => setUtil(e.target.value)} />
            </div>
            <div>
              <label className="field-label">Lặp (Median)</label>
              <select className="select" value={repeats} onChange={(e) => setRepeats(Number(e.target.value))}>
                <option value={1}>1 lần</option>
                <option value={3}>3 lần</option>
                <option value={5}>5 lần</option>
                <option value={10}>10 lần</option>
              </select>
            </div>
            <div>
              <label className="field-label">Warmup</label>
              <input type="number" className="input" min={0} max={5} value={warmup} onChange={(e) => setWarmup(Number(e.target.value))} />
            </div>
            <div>
              <label className="field-label" title="Để trống để tự suy ra ngưỡng τ từ Top-K AU">Minsup (gốc)</label>
              <input
                type="number"
                step="any"
                className="input"
                placeholder={thresholdMode === 'minau' ? String(minau) : 'Tự lấy τ'}
                disabled={thresholdMode === 'minau'}
                value={thresholdMode === 'minau' ? '' : minsupOverride}
                onChange={(e) => setMinsupOverride(e.target.value)}
              />
            </div>
            <div>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={isRunning || !selectedDatasetId || selectedAlgos.length === 0}
                style={{ width: '100%', height: 35 }}
              >
                <Play size={15} />
                {isRunning ? 'Đang benchmark...' : 'Chạy so sánh'}
              </button>
            </div>
          </div>

          <div>
            <span className="field-label">Chọn các thuật toán cần đối chiếu</span>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 8 }}>
              {algorithms.map((algo) => {
                const checked = selectedAlgos.includes(algo.id);
                return (
                  <label
                    key={algo.id}
                    style={{
                      display: 'flex',
                      alignItems: 'flex-start',
                      gap: 8,
                      padding: '8px 10px',
                      borderRadius: 8,
                      border: `1px solid ${checked ? 'var(--primary)' : 'var(--border)'}`,
                      background: checked ? 'var(--primary-soft)' : 'var(--surface)',
                      cursor: algo.available ? 'pointer' : 'not-allowed',
                      opacity: algo.available ? 1 : 0.5,
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      disabled={!algo.available}
                      onChange={() => toggleAlgo(algo.id)}
                      style={{ marginTop: 3 }}
                    />
                    <div style={{ fontSize: 12 }}>
                      <div style={{ fontWeight: 700, display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                        <span style={{ color: ALGO_COLORS[algo.id] ?? 'var(--text)' }}>{algo.name}</span>
                        <span className={`badge ${algo.category === 'AU' ? 'badge-amber' : 'badge-teal'}`}>
                          {algo.category}
                        </span>
                      </div>
                      <div style={{ color: 'var(--text-soft)', fontSize: 11, marginTop: 2 }}>{algo.description}</div>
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

      {compareRes && (
        <>
          {/* Summary KPI strip */}
          {summaryStats && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', gap: 12 }}>
              <div className="card card-body" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <span className="field-label" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <Zap size={13} color="#0d9488" /> Nhanh nhất ({timeSource === 'wall' ? 'Wall-clock' : 'Internal CLI'})
                </span>
                <strong style={{ fontSize: 16 }}>{summaryStats.fastest.name}</strong>
                <span className="mono" style={{ fontSize: 12, color: 'var(--teal)' }}>
                  Wall {summaryStats.fastest.wall_ms!.median.toFixed(2)} ms · CLI {summaryStats.fastest.internal_ms!.median.toFixed(2)} ms
                  {summaryStats.speedup > 0 ? ` · ${summaryStats.speedup.toFixed(2)}× vs ${summaryStats.baseline.name}` : ''}
                </span>
              </div>

              <div className="card card-body" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <span className="field-label" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <HardDrive size={13} color="#2563eb" /> Peak Working Set thấp nhất
                </span>
                <strong style={{ fontSize: 16 }}>{summaryStats.lowestWs.name}</strong>
                <span className="mono" style={{ fontSize: 12, color: 'var(--primary)' }}>
                  {summaryStats.lowestWs.peak_ws_mb!.median.toFixed(3)} MB RAM vật lý
                </span>
              </div>

              <div className="card card-body" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <span className="field-label" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <HardDrive size={13} color="#059669" /> Peak Commit RAM thấp nhất
                </span>
                <strong style={{ fontSize: 16 }}>{summaryStats.lowestCommit.name}</strong>
                <span className="mono" style={{ fontSize: 12, color: '#059669' }}>
                  {summaryStats.lowestCommit.peak_commit_mb!.median.toFixed(3)} MB (giảm {summaryStats.commitRatio.toFixed(1)}× so với {summaryStats.highestCommit.name})
                </span>
              </div>

              <div className="card card-body" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <span className="field-label" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <Timer size={13} color="#d97706" /> Ngưỡng đối chiếu (τ / minsup)
                </span>
                <strong style={{ fontSize: 16 }} className="mono">
                  {compareRes.minsup_used !== null ? compareRes.minsup_used.toFixed(3) : `Top-${compareRes.k}`}
                </strong>
                <span style={{ fontSize: 12, color: 'var(--text-soft)' }}>
                  Dataset {compareRes.dataset.name} · gap=[{compareRes.mingap}, {compareRes.maxgap}] · {compareRes.warmup ?? 0} warmup + {compareRes.repeats} đo
                </span>
              </div>
            </div>
          )}

          {/* Chart display options */}
          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'center', padding: '0 4px', fontSize: 12, fontWeight: 600 }}>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <span>Đo thời gian:</span>
              <select
                className="select"
                style={{ width: 'auto', padding: '4px 8px', fontSize: 12 }}
                value={timeSource}
                onChange={(e) => setTimeSource(e.target.value as 'wall' | 'internal')}
              >
                <option value="wall">Wall-clock (tổng tiến trình)</option>
                <option value="internal">Internal C++ (bên trong thuật toán)</option>
              </select>
            </label>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <input type="checkbox" checked={useLogTime} onChange={(e) => setUseLogTime(e.target.checked)} />
              Thang Log10 (Thời gian)
            </label>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <input type="checkbox" checked={useLogRam} onChange={(e) => setUseLogRam(e.target.checked)} />
              Thang Log10 (Commit RAM)
            </label>
          </div>

          <ComparisonBarChart
            title={`So sánh thời gian chạy (${timeSource === 'wall' ? 'Wall-clock' : 'Internal C++'}) — ${compareRes.dataset.name}`}
            subtitle={`${compareRes.threshold_mode === 'minau' ? `minau=${compareRes.minau_used}` : `k=${compareRes.k}`}, gap=[${compareRes.mingap},${compareRes.maxgap}], warmup=${compareRes.warmup ?? 0}, lặp=${compareRes.repeats}`}
            unit="ms"
            items={compareRes.results}
            getStat={(r) => (timeSource === 'wall' ? r.wall_ms : r.internal_ms)}
            useLogScale={useLogTime}
            filePrefix={`compare_runtime_${compareRes.dataset.name}`}
          />

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(460px, 1fr))', gap: 16 }}>
            <ComparisonBarChart
              title={`RAM vật lý đỉnh (Peak Working Set) — ${compareRes.dataset.name}`}
              subtitle="Lượng RAM thực tế tiến trình chạm tới trong quá trình chạy"
              unit="MB"
              items={compareRes.results}
              getStat={(r) => r.peak_ws_mb}
              useLogScale={false}
              filePrefix={`compare_ws_ram_${compareRes.dataset.name}`}
            />
            <ComparisonBarChart
              title={`RAM cấp phát ảo đỉnh (Peak Commit RAM) — ${compareRes.dataset.name}`}
              subtitle="Thể hiện rõ bộ nhớ tĩnh (~1.15 GB ở bản gốc) so với LowRAM (~1–5 MB)"
              unit="MB"
              items={compareRes.results}
              getStat={(r) => r.peak_commit_mb}
              useLogScale={useLogRam}
              filePrefix={`compare_commit_ram_${compareRes.dataset.name}`}
            />
          </div>

          {/* Results table */}
          <section className="card">
            <div className="card-header">
              <h3 className="card-title">Bảng đối chiếu chi tiết tốc độ & bộ nhớ</h3>
              <button type="button" className="btn btn-sm" onClick={exportCsv}>
                <Download size={14} /> Xuất CSV đối chiếu
              </button>
            </div>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Thuật toán</th>
                    <th>Nhóm</th>
                    <th>Trạng thái</th>
                    <th>Ngưỡng</th>
                    <th style={{ textAlign: 'right' }}>Wall (ms)</th>
                    <th style={{ textAlign: 'right' }}>Internal (ms)</th>
                    <th style={{ textAlign: 'right' }}>Peak WS (MB)</th>
                    <th style={{ textAlign: 'right' }}>Peak Commit (MB)</th>
                    <th style={{ textAlign: 'right' }}>Tăng tốc</th>
                    <th style={{ textAlign: 'right' }}>Mẫu</th>
                    <th style={{ textAlign: 'right' }}>Ứng viên</th>
                    <th>Ghi chú</th>
                  </tr>
                </thead>
                <tbody>
                  {compareRes.results.map((r) => {
                    const baseStat = timeSource === 'wall' ? summaryStats?.baseline.wall_ms : summaryStats?.baseline.internal_ms;
                    const myStat = timeSource === 'wall' ? r.wall_ms : r.internal_ms;
                    const spd =
                      r.status === 'ok' && myStat && myStat.median > 0 && baseStat && baseStat.median > 0
                        ? baseStat.median / myStat.median
                        : null;
                    return (
                      <tr key={r.id}>
                        <td style={{ fontWeight: 700, color: ALGO_COLORS[r.id] ?? 'var(--text)' }}>{r.name}</td>
                        <td>
                          <span className={`badge ${r.category === 'AU' ? 'badge-amber' : 'badge-teal'}`}>
                            {r.category}
                          </span>
                        </td>
                        <td>
                          <span className={`badge ${r.status === 'ok' ? 'badge-teal' : 'badge-amber'}`}>
                            {r.status}
                          </span>
                        </td>
                        <td className="mono">{r.threshold_used || '—'}</td>
                        <td className="mono" style={{ textAlign: 'right', fontWeight: timeSource === 'wall' ? 700 : 500 }}>
                          {r.wall_ms
                            ? `${r.wall_ms.median.toFixed(2)}${r.repeats >= 2 ? ` (±${r.wall_ms.iqr.toFixed(2)})` : ''}`
                            : '—'}
                        </td>
                        <td className="mono" style={{ textAlign: 'right', fontWeight: timeSource === 'internal' ? 700 : 500 }}>
                          {r.internal_ms
                            ? `${r.internal_ms.median.toFixed(2)}${r.repeats >= 2 ? ` (±${r.internal_ms.iqr.toFixed(2)})` : ''}`
                            : '—'}
                        </td>
                        <td className="mono" style={{ textAlign: 'right', fontWeight: 600 }}>
                          {r.peak_ws_mb ? r.peak_ws_mb.median.toFixed(3) : '—'}
                          {r.cli_ram_mb ? (
                            <div style={{ fontSize: 10, color: 'var(--text-soft)', fontWeight: 400 }}>
                              CLI: {r.cli_ram_mb.median.toFixed(3)}
                            </div>
                          ) : null}
                        </td>
                        <td className="mono" style={{ textAlign: 'right', fontWeight: 600 }}>
                          {r.peak_commit_mb ? r.peak_commit_mb.median.toFixed(3) : '—'}
                        </td>
                        <td className="mono" style={{ textAlign: 'right', color: 'var(--teal)', fontWeight: 700 }}>
                          {spd !== null ? `${spd.toFixed(2)}×` : '—'}
                        </td>
                        <td className="mono" style={{ textAlign: 'right' }}>{r.status === 'ok' ? r.patterns_returned : '—'}</td>
                        <td className="mono" style={{ textAlign: 'right' }}>{r.status === 'ok' ? r.candidates.toLocaleString() : '—'}</td>
                        <td style={{ fontSize: 12, color: 'var(--text-soft)', maxWidth: 300 }}>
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
        </>
      )}
    </div>
  );
};
