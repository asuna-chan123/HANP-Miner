import React, { useEffect, useMemo, useRef, useState } from 'react';
import { BarChart3, Download, FileSpreadsheet, Upload } from 'lucide-react';
import {
  getDefaultBenchmark,
  getTnospBenchmark,
  uploadBenchmarkCsv,
  type BenchmarkRow,
  type BenchmarkSummaryResponse,
} from '../api';
import { downloadSvgElement } from './NettreeView';

interface StatGroup {
  configKey: string;
  dataset: string;
  gap: string;
  paramLabel: string;
  mode: string;
  n: number;
  timeMedian: number;
  timeQ1: number;
  timeQ3: number;
  timeIqr: number;
  ramN: number;
  ramMedian: number | null;
  ramQ1: number | null;
  ramQ3: number | null;
  ramIqr: number | null;
}

const MODE_COLORS: Record<string, string> = {
  hanp_orig: '#991b1b',
  netgap: '#dc2626',
  dfom_seq: '#d97706',
  dfom_idx: '#2563eb',
  dfom_bound: '#7c3aed',
  dfom_full: '#0d9488',
};

const FALLBACK_PALETTE = ['#0284c7', '#db2777', '#65a30d', '#ea580c', '#4f46e5'];

function modeColor(mode: string, idx: number): string {
  return MODE_COLORS[mode] ?? FALLBACK_PALETTE[idx % FALLBACK_PALETTE.length];
}

function quantile(sorted: number[], p: number): number {
  if (sorted.length === 0) return 0;
  if (sorted.length === 1) return sorted[0];
  const pos = (sorted.length - 1) * p;
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
}

function summarizeMetric(values: number[]): { median: number; q1: number; q3: number; iqr: number } {
  const sorted = [...values].sort((a, b) => a - b);
  const q1 = quantile(sorted, 0.25);
  const median = quantile(sorted, 0.5);
  const q3 = quantile(sorted, 0.75);
  return { median, q1, q3, iqr: q3 - q1 };
}

interface ChartProps {
  title: string;
  subtitle: string;
  unit: string;
  groups: StatGroup[];
  modes: string[];
  metric: 'time' | 'ram';
  useLogScale: boolean;
  filePrefix: string;
  emptyReason?: string;
}

const GroupedMetricChart: React.FC<ChartProps> = ({
  title,
  subtitle,
  unit,
  groups,
  modes,
  metric,
  useLogScale,
  filePrefix,
  emptyReason,
}) => {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [hoveredKey, setHoveredKey] = useState<string | null>(null);

  const validGroups = useMemo(
    () =>
      metric === 'ram'
        ? groups.filter((g) => g.ramN > 0 && g.ramMedian !== null)
        : groups,
    [groups, metric]
  );

  const configKeys = useMemo(() => {
    const seen = new Set<string>();
    const list: string[] = [];
    for (const g of validGroups) {
      if (!seen.has(g.configKey)) {
        seen.add(g.configKey);
        list.push(g.configKey);
      }
    }
    return list;
  }, [validGroups]);

  const groupLookup = useMemo(() => {
    const map = new Map<string, StatGroup>();
    for (const g of validGroups) {
      map.set(`${g.configKey}__${g.mode}`, g);
    }
    return map;
  }, [validGroups]);

  const maxVal = useMemo(() => {
    let m = 0;
    for (const g of validGroups) {
      const hi = metric === 'time' ? g.timeQ3 : (g.ramQ3 ?? 0);
      if (hi > m) m = hi;
    }
    return m > 0 ? m : 1;
  }, [validGroups, metric]);

  const minVal = useMemo(() => {
    if (!useLogScale) return 0;
    let m = Infinity;
    for (const g of validGroups) {
      const lo = metric === 'time' ? g.timeQ1 : (g.ramQ1 ?? 0);
      if (lo > 0 && lo < m) m = lo;
    }
    return Number.isFinite(m) ? Math.max(0.1, m * 0.5) : 0.1;
  }, [validGroups, metric, useLogScale]);

  const padLeft = 72;
  const padRight = 24;
  const padTop = 58;
  const padBottom = 96;
  const chartH = 260;
  const groupWidth = Math.max(64, modes.length * 16 + 24);
  const chartW = Math.max(760 - padLeft - padRight, configKeys.length * groupWidth);
  const svgW = padLeft + chartW + padRight;
  const svgH = padTop + chartH + padBottom;

  const yPos = (val: number): number => {
    if (useLogScale) {
      const safeVal = Math.max(val, minVal);
      const loLog = Math.log10(minVal);
      const hiLog = Math.log10(maxVal * 1.15);
      const frac = hiLog > loLog ? (Math.log10(safeVal) - loLog) / (hiLog - loLog) : 0;
      return padTop + chartH - Math.max(0, Math.min(1, frac)) * chartH;
    }
    const frac = val / (maxVal * 1.12);
    return padTop + chartH - Math.max(0, Math.min(1, frac)) * chartH;
  };

  const ticks = useMemo(() => {
    if (useLogScale) {
      const loExp = Math.floor(Math.log10(minVal));
      const hiExp = Math.ceil(Math.log10(maxVal * 1.15));
      const out: number[] = [];
      for (let e = loExp; e <= hiExp; e++) {
        const v = Math.pow(10, e);
        if (v >= minVal * 0.9 && v <= maxVal * 1.2) out.push(v);
      }
      return out.length > 0 ? out : [minVal, maxVal];
    }
    const count = 5;
    const top = maxVal * 1.12;
    return Array.from({ length: count + 1 }, (_, i) => (top * i) / count);
  }, [maxVal, minVal, useLogScale]);

  const hovered = hoveredKey ? groupLookup.get(hoveredKey) ?? null : null;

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
            disabled={configKeys.length === 0}
            onClick={() => downloadSvgElement(svgRef.current, filePrefix, false)}
          >
            <Download size={14} /> SVG
          </button>
          <button
            type="button"
            className="btn btn-sm"
            disabled={configKeys.length === 0}
            onClick={() => downloadSvgElement(svgRef.current, filePrefix, true)}
          >
            <Download size={14} /> PNG (Báo cáo)
          </button>
        </div>
      </div>

      <div className="card-body">
        {configKeys.length === 0 ? (
          <div style={{ padding: 28, textAlign: 'center', color: 'var(--text-soft)', fontSize: 13 }}>
            {emptyReason ?? 'Không có dữ liệu khớp bộ lọc hiện tại.'}
          </div>
        ) : (
          <>
            <div style={{ overflowX: 'auto' }}>
              <svg
                ref={svgRef}
                viewBox={`0 0 ${svgW} ${svgH}`}
                style={{ width: '100%', minWidth: Math.min(svgW, 740), height: 'auto', display: 'block' }}
              >
                <text x={padLeft} y={22} fontSize={14} fontWeight={700} fill="#0f172a">
                  {title} ({unit})
                </text>

                {modes.map((m, idx) => {
                  const lx = padLeft + idx * 114;
                  return (
                    <g key={m} transform={`translate(${lx}, 34)`}>
                      <rect width={11} height={11} rx={2} fill={modeColor(m, idx)} />
                      <text x={16} y={10} fontSize={11} fontWeight={600} fill="#334155" fontFamily="monospace">
                        {m}
                      </text>
                    </g>
                  );
                })}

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

                <text
                  x={18}
                  y={padTop + chartH / 2}
                  textAnchor="middle"
                  fontSize={11}
                  fontWeight={600}
                  fill="#475569"
                  transform={`rotate(-90 18 ${padTop + chartH / 2})`}
                >
                  {metric === 'time' ? `Runtime (${unit})` : `Peak RAM (${unit})`}
                </text>

                {configKeys.map((ck, cIdx) => {
                  const gx = padLeft + cIdx * groupWidth + 10;
                  const usableW = groupWidth - 20;
                  const barW = Math.max(6, Math.min(20, usableW / Math.max(1, modes.length) - 2));
                  const totalBarsW = modes.length * (barW + 2);
                  const offsetX = gx + (usableW - totalBarsW) / 2;

                  return (
                    <g key={ck}>
                      {modes.map((m, mIdx) => {
                        const stat = groupLookup.get(`${ck}__${m}`);
                        if (!stat) return null;
                        const med = metric === 'time' ? stat.timeMedian : stat.ramMedian;
                        const q1 = metric === 'time' ? stat.timeQ1 : stat.ramQ1;
                        const q3 = metric === 'time' ? stat.timeQ3 : stat.ramQ3;
                        const count = metric === 'time' ? stat.n : stat.ramN;
                        if (med === null || q1 === null || q3 === null) return null;
                        const bx = offsetX + mIdx * (barW + 2);
                        const by = yPos(med);
                        const baseY = padTop + chartH;
                        const bh = Math.max(2, baseY - by);
                        const color = modeColor(m, mIdx);
                        const key = `${ck}__${m}`;

                        return (
                          <g
                            key={key}
                            onMouseEnter={() => setHoveredKey(key)}
                            onMouseLeave={() => setHoveredKey(null)}
                            style={{ cursor: 'pointer' }}
                          >
                            <rect
                              x={bx}
                              y={by}
                              width={barW}
                              height={bh}
                              rx={2}
                              fill={color}
                              fillOpacity={hoveredKey === key ? 1 : 0.86}
                            />
                            {count > 1 && (
                              <g stroke="#0f172a" strokeWidth={1.3}>
                                <line x1={bx + barW / 2} y1={yPos(q3)} x2={bx + barW / 2} y2={yPos(q1)} />
                                <line x1={bx + 2} y1={yPos(q3)} x2={bx + barW - 2} y2={yPos(q3)} />
                                <line x1={bx + 2} y1={yPos(q1)} x2={bx + barW - 2} y2={yPos(q1)} />
                              </g>
                            )}
                          </g>
                        );
                      })}

                      <text
                        x={gx + usableW / 2}
                        y={padTop + chartH + 14}
                        textAnchor="end"
                        fontSize={10}
                        fill="#334155"
                        fontFamily="monospace"
                        transform={`rotate(-35 ${gx + usableW / 2} ${padTop + chartH + 14})`}
                      >
                        {ck}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>

            <div style={{ marginTop: 8, minHeight: 22, fontSize: 12, color: 'var(--text-muted)' }}>
              {hovered ? (
                <span className="mono">
                  <strong>{hovered.configKey}</strong> · mode=<strong>{hovered.mode}</strong> (n={metric === 'time' ? hovered.n : hovered.ramN}):{' '}
                  {metric === 'time'
                    ? `Median=${hovered.timeMedian.toFixed(3)} ms, Q1–Q3=[${hovered.timeQ1.toFixed(3)}, ${hovered.timeQ3.toFixed(3)}], IQR=${hovered.timeIqr.toFixed(3)} ms`
                    : `Median=${hovered.ramMedian!.toFixed(3)} MB, Q1–Q3=[${hovered.ramQ1!.toFixed(3)}, ${hovered.ramQ3!.toFixed(3)}], IQR=${hovered.ramIqr!.toFixed(3)} MB`}
                </span>
              ) : (
                <span>Di chuột lên cột để xem chi tiết trung vị (Median) và khoảng tứ phân vị (Q1–Q3 / IQR).</span>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
};

export const BenchmarkPanel: React.FC = () => {
  const [data, setData] = useState<BenchmarkSummaryResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(false);

  const [selectedDatasets, setSelectedDatasets] = useState<string[]>([]);
  const [selectedGaps, setSelectedGaps] = useState<string[]>([]);
  const [selectedParams, setSelectedParams] = useState<string[]>([]);
  const [selectedModes, setSelectedModes] = useState<string[]>([]);
  const [useLogScale, setUseLogScale] = useState<boolean>(true);
  const csvInputRef = useRef<HTMLInputElement | null>(null);

  const applyData = (res: BenchmarkSummaryResponse) => {
    setData(res);
    setSelectedDatasets(res.datasets);
    setSelectedGaps(res.gaps);
    setSelectedParams(res.params);
    setSelectedModes(res.modes);
    setError(null);
  };

  const loadDefault = async () => {
    setLoading(true);
    try {
      const res = await getDefaultBenchmark();
      applyData(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Không tải được CSV HANP-Miner mặc định');
    } finally {
      setLoading(false);
    }
  };

  const loadTnosp = async () => {
    setLoading(true);
    try {
      const res = await getTnospBenchmark();
      applyData(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Không tải được CSV TNOSP');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDefault();
  }, []);

  const handleUploadCsv = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setLoading(true);
    try {
      const res = await uploadBenchmarkCsv(file);
      applyData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Lỗi đọc file CSV');
    } finally {
      setLoading(false);
      e.target.value = '';
    }
  };

  const filteredRows = useMemo(() => {
    if (!data) return [] as BenchmarkRow[];
    return data.rows.filter(
      (r) =>
        selectedDatasets.includes(r.dataset) &&
        selectedGaps.includes(r.gap) &&
        selectedParams.includes(r.param_label) &&
        selectedModes.includes(r.mode)
    );
  }, [data, selectedDatasets, selectedGaps, selectedParams, selectedModes]);

  const statGroups = useMemo(() => {
    const map = new Map<string, BenchmarkRow[]>();
    for (const r of filteredRows) {
      const configKey = `${r.dataset} ${r.gap} ${r.param_label}`;
      const fullKey = `${configKey}__${r.mode}`;
      const arr = map.get(fullKey) ?? [];
      arr.push(r);
      map.set(fullKey, arr);
    }

    const out: StatGroup[] = [];
    for (const [, rows] of map) {
      const first = rows[0];
      const tStat = summarizeMetric(rows.map((x) => x.total_ms));
      const validRamVals = rows.map((x) => x.peak_ram_mb).filter((v): v is number => v !== null);
      const rStat = validRamVals.length > 0 ? summarizeMetric(validRamVals) : null;
      out.push({
        configKey: `${first.dataset} ${first.gap} ${first.param_label}`,
        dataset: first.dataset,
        gap: first.gap,
        paramLabel: first.param_label,
        mode: first.mode,
        n: rows.length,
        timeMedian: tStat.median,
        timeQ1: tStat.q1,
        timeQ3: tStat.q3,
        timeIqr: tStat.iqr,
        ramN: validRamVals.length,
        ramMedian: rStat ? rStat.median : null,
        ramQ1: rStat ? rStat.q1 : null,
        ramQ3: rStat ? rStat.q3 : null,
        ramIqr: rStat ? rStat.iqr : null,
      });
    }
    return out;
  }, [filteredRows]);

  const activeHasRepeats = useMemo(() => statGroups.some((g) => g.n >= 2), [statGroups]);

  const toggleItem = <T,>(list: T[], val: T, setter: React.Dispatch<React.SetStateAction<T[]>>) => {
    setter(list.includes(val) ? list.filter((x) => x !== val) : [...list, val]);
  };

  const exportAggregatedCsv = () => {
    if (statGroups.length === 0) return;
    const header = [
      'Dataset', 'Gap', 'Param', 'Mode', 'Runs',
      'TimeMedianMs', 'TimeQ1Ms', 'TimeQ3Ms', 'TimeIQRMs',
      'RamRuns', 'RamMedianMB', 'RamQ1MB', 'RamQ3MB', 'RamIQRMB',
    ];
    const lines = [
      header.join(','),
      ...statGroups.map((g) =>
        [
          g.dataset, `"${g.gap}"`, `"${g.paramLabel}"`, g.mode, g.n,
          g.timeMedian.toFixed(3), g.timeQ1.toFixed(3), g.timeQ3.toFixed(3), g.timeIqr.toFixed(3),
          g.ramN,
          g.ramMedian !== null ? g.ramMedian.toFixed(3) : '',
          g.ramQ1 !== null ? g.ramQ1.toFixed(3) : '',
          g.ramQ3 !== null ? g.ramQ3.toFixed(3) : '',
          g.ramIqr !== null ? g.ramIqr.toFixed(3) : '',
        ].join(',')
      ),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `benchmark_summary_${data?.filename ?? 'export'}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <section className="card">
        <div className="card-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <h2 className="card-title">
              <BarChart3 size={16} color="#2563eb" />
              Phân tích Benchmark CSV & Biểu đồ báo cáo
            </h2>
            {data && (
              <span className="badge badge-primary">
                {data.filename} · {filteredRows.length}/{data.rows.length} dòng
              </span>
            )}
            {data && (
              <span className={`badge ${activeHasRepeats ? 'badge-teal' : 'badge-amber'}`}>
                {activeHasRepeats
                  ? 'Có chạy lặp: hiển thị Trung vị + IQR (Q1–Q3)'
                  : 'Mỗi cấu hình 1 dòng (tải CSV chạy lặp để hiện thanh IQR)'}
              </span>
            )}
          </div>

          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, fontWeight: 600 }}>
              <input
                type="checkbox"
                checked={useLogScale}
                onChange={(e) => setUseLogScale(e.target.checked)}
              />
              Thang Log10 (Runtime)
            </label>
            <button type="button" className="btn btn-sm" onClick={loadDefault} disabled={loading}>
              <FileSpreadsheet size={14} /> CSV HANP (minau)
            </button>
            <button type="button" className="btn btn-sm" onClick={loadTnosp} disabled={loading}>
              <FileSpreadsheet size={14} /> CSV TNOSP (k)
            </button>
            <input
              ref={csvInputRef}
              type="file"
              accept=".csv"
              style={{ display: 'none' }}
              onChange={handleUploadCsv}
            />
            <button type="button" className="btn btn-sm btn-primary" onClick={() => csvInputRef.current?.click()} disabled={loading}>
              <Upload size={14} /> Nhập CSV khác
            </button>
          </div>
        </div>

        {error && (
          <div style={{ padding: 12 }}>
            <div className="error-banner">{error}</div>
          </div>
        )}

        {data && data.missing_ram_rows > 0 && (
          <div style={{ padding: '10px 16px 0' }}>
            <div
              style={{
                background: 'var(--amber-soft)',
                border: '1px solid #fde68a',
                borderRadius: 8,
                padding: '8px 12px',
                fontSize: 12,
                color: '#92400e',
              }}
            >
              <strong>Lưu ý dữ liệu thiếu:</strong> Có {data.missing_ram_rows}/{data.rows.length} dòng thiếu số đo RAM (cột PeakRamMB trống hoặc không tồn tại). Các dòng này được giữ giá trị trống (<code>null</code>) và không bị gán thành <code>0 MB</code> giả.
            </div>
          </div>
        )}

        {data && (
          <div className="card-body" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 14 }}>
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                <span className="field-label" style={{ margin: 0 }}>Dataset</span>
                <button type="button" className="btn btn-sm" style={{ padding: '1px 6px', fontSize: 11 }} onClick={() => setSelectedDatasets(data.datasets)}>Tất cả</button>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {data.datasets.map((ds) => (
                  <label key={ds} className="badge" style={{ cursor: 'pointer', background: selectedDatasets.includes(ds) ? 'var(--primary-soft)' : undefined }}>
                    <input
                      type="checkbox"
                      checked={selectedDatasets.includes(ds)}
                      onChange={() => toggleItem(selectedDatasets, ds, setSelectedDatasets)}
                      style={{ marginRight: 4 }}
                    />
                    {ds}
                  </label>
                ))}
              </div>
            </div>

            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                <span className="field-label" style={{ margin: 0 }}>Gap</span>
                <button type="button" className="btn btn-sm" style={{ padding: '1px 6px', fontSize: 11 }} onClick={() => setSelectedGaps(data.gaps)}>Tất cả</button>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {data.gaps.map((g) => (
                  <label key={g} className="badge mono" style={{ cursor: 'pointer', background: selectedGaps.includes(g) ? 'var(--primary-soft)' : undefined }}>
                    <input
                      type="checkbox"
                      checked={selectedGaps.includes(g)}
                      onChange={() => toggleItem(selectedGaps, g, setSelectedGaps)}
                      style={{ marginRight: 4 }}
                    />
                    {g}
                  </label>
                ))}
              </div>
            </div>

            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                <span className="field-label" style={{ margin: 0 }}>Tham số (MinAU / K)</span>
                <button type="button" className="btn btn-sm" style={{ padding: '1px 6px', fontSize: 11 }} onClick={() => setSelectedParams(data.params)}>Tất cả</button>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {data.params.map((pVal) => (
                  <label key={pVal} className="badge mono" style={{ cursor: 'pointer', background: selectedParams.includes(pVal) ? 'var(--primary-soft)' : undefined }}>
                    <input
                      type="checkbox"
                      checked={selectedParams.includes(pVal)}
                      onChange={() => toggleItem(selectedParams, pVal, setSelectedParams)}
                      style={{ marginRight: 4 }}
                    />
                    {pVal}
                  </label>
                ))}
              </div>
            </div>

            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                <span className="field-label" style={{ margin: 0 }}>Mode</span>
                <button type="button" className="btn btn-sm" style={{ padding: '1px 6px', fontSize: 11 }} onClick={() => setSelectedModes(data.modes)}>Tất cả</button>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {data.modes.map((m) => (
                  <label key={m} className="badge mono" style={{ cursor: 'pointer', background: selectedModes.includes(m) ? 'var(--primary-soft)' : undefined }}>
                    <input
                      type="checkbox"
                      checked={selectedModes.includes(m)}
                      onChange={() => toggleItem(selectedModes, m, setSelectedModes)}
                      style={{ marginRight: 4 }}
                    />
                    {m}
                  </label>
                ))}
              </div>
            </div>
          </div>
        )}
      </section>

      <GroupedMetricChart
        title="Thời gian chạy theo cấu hình (TotalMs)"
        subtitle={
          activeHasRepeats
            ? 'Hiển thị trung vị (cột) và khoảng tứ phân vị Q1–Q3 (thanh sai số)'
            : 'So sánh thời gian chạy giữa các chế độ theo từng cấu hình'
        }
        unit="ms"
        groups={statGroups}
        modes={selectedModes}
        metric="time"
        useLogScale={useLogScale}
        filePrefix="hanp_runtime_chart"
      />

      <GroupedMetricChart
        title="RAM đỉnh theo cấu hình (PeakRamMB)"
        subtitle={
          activeHasRepeats
            ? 'Hiển thị trung vị (cột) và khoảng tứ phân vị Q1–Q3 (thanh sai số)'
            : 'So sánh mức sử dụng RAM đỉnh giữa các chế độ'
        }
        unit="MB"
        groups={statGroups}
        modes={selectedModes}
        metric="ram"
        useLogScale={false}
        filePrefix="hanp_peak_ram_chart"
        emptyReason="CSV hiện tại không có số đo RAM hợp lệ (thiếu cột PeakRamMB hoặc giá trị trống) — không vẽ 0 MB giả."
      />

      <section className="card">
        <div className="card-header">
          <h3 className="card-title">Bảng tổng hợp số liệu (Trung vị & Khoảng tứ phân vị)</h3>
          <button type="button" className="btn btn-sm" onClick={exportAggregatedCsv} disabled={statGroups.length === 0}>
            <Download size={14} /> Xuất CSV tổng hợp
          </button>
        </div>
        <div className="table-scroll" style={{ maxHeight: 360 }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Dataset</th>
                <th>Gap</th>
                <th>Tham số</th>
                <th>Mode</th>
                <th style={{ textAlign: 'right' }}>Lần chạy (n)</th>
                <th style={{ textAlign: 'right' }}>Thời gian Median (ms)</th>
                <th style={{ textAlign: 'right' }}>IQR Thời gian [Q1–Q3]</th>
                <th style={{ textAlign: 'right' }}>RAM Median (MB)</th>
                <th style={{ textAlign: 'right' }}>IQR RAM [Q1–Q3]</th>
              </tr>
            </thead>
            <tbody>
              {statGroups.map((g, idx) => (
                <tr key={`${g.configKey}-${g.mode}-${idx}`}>
                  <td>{g.dataset}</td>
                  <td className="mono">{g.gap}</td>
                  <td className="mono">{g.paramLabel}</td>
                  <td className="mono" style={{ fontWeight: 700, color: modeColor(g.mode, idx) }}>{g.mode}</td>
                  <td className="mono" style={{ textAlign: 'right' }}>{g.n}</td>
                  <td className="mono" style={{ textAlign: 'right', fontWeight: 600 }}>{g.timeMedian.toFixed(3)}</td>
                  <td className="mono" style={{ textAlign: 'right', color: 'var(--text-soft)' }}>
                    {g.n >= 2 ? `${g.timeIqr.toFixed(3)} [${g.timeQ1.toFixed(2)}–${g.timeQ3.toFixed(2)}]` : '—'}
                  </td>
                  <td className="mono" style={{ textAlign: 'right', fontWeight: 600 }}>
                    {g.ramMedian !== null ? g.ramMedian.toFixed(3) : <span style={{ color: 'var(--text-soft)' }}>— (thiếu)</span>}
                  </td>
                  <td className="mono" style={{ textAlign: 'right', color: 'var(--text-soft)' }}>
                    {g.ramN >= 2 && g.ramIqr !== null && g.ramQ1 !== null && g.ramQ3 !== null
                      ? `${g.ramIqr.toFixed(3)} [${g.ramQ1.toFixed(2)}–${g.ramQ3.toFixed(2)}]`
                      : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
