import React, { useEffect, useMemo, useState } from 'react';
import { BookCheck, CheckCircle2, Download, ShieldCheck, XCircle } from 'lucide-react';
import {
  getAlgorithms,
  runPaperEx5Verify,
  streamVerify,
  type AlgorithmInfo,
  type DatasetInfo,
  type VerifyModeReport,
  type VerifyResponse,
} from '../api';
import { LiveLogPanel, type LiveLogEntry } from './LiveLogPanel';

interface VerifyPanelProps {
  datasets: DatasetInfo[];
  selectedDatasetId: string;
  onSelectDataset: (id: string) => void;
}

const ALGO_COLORS: Record<string, string> = {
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

function nowStr(): string {
  return new Date().toTimeString().slice(0, 8);
}

export const VerifyPanel: React.FC<VerifyPanelProps> = ({
  datasets,
  selectedDatasetId,
  onSelectDataset,
}) => {
  const [algorithms, setAlgorithms] = useState<AlgorithmInfo[]>([]);
  const [selectedAlgos, setSelectedAlgos] = useState<string[]>([
    'hanp_fast',
    'topk_au_netgap',
    'topk_au_dfom',
    'topk_au_bound',
    'lowram_full',
  ]);
  const [thresholdMode, setThresholdMode] = useState<'minau' | 'topk'>('minau');
  const [minau, setMinau] = useState<number>(2500);
  const [k, setK] = useState<number>(20);
  const [mingap, setMingap] = useState<number>(0);
  const [maxgap, setMaxgap] = useState<number>(3);
  const [util, setUtil] = useState<string>('dna');

  const [isRunning, setIsRunning] = useState(false);
  const [currentStatus, setCurrentStatus] = useState('');
  const [logs, setLogs] = useState<LiveLogEntry[]>([]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [verifyRes, setVerifyRes] = useState<VerifyResponse | null>(null);
  const [activeMode, setActiveMode] = useState<string | null>(null);
  const [onlyDiffs, setOnlyDiffs] = useState<boolean>(false);

  // Exclude hanp_orig because it is the default Ground Truth reference
  const targetAlgorithms = useMemo(
    () => algorithms.filter((a) => a.id !== 'hanp_orig'),
    [algorithms]
  );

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
    setLogs((prev) => [...prev, { time: nowStr(), text, kind }]);
  };

  const handleRunVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedDatasetId || selectedAlgos.length === 0) return;
    setIsRunning(true);
    setErrorMsg(null);
    setLogs([]);
    setVerifyRes(null);
    setActiveMode(null);
    setCurrentStatus('Đang khởi tạo kiểm chứng...');

    try {
      await streamVerify(
        {
          dataset_id: selectedDatasetId,
          threshold_mode: thresholdMode,
          minau: thresholdMode === 'minau' ? Math.max(0.001, Number(minau) || 1) : null,
          k: thresholdMode === 'topk' ? Math.max(1, Number(k) || 1) : null,
          mingap: Math.max(0, Number(mingap) || 0),
          maxgap: Math.max(Number(mingap) || 0, Number(maxgap) || 0),
          util: util.trim() || 'dna',
          algorithms: selectedAlgos,
        },
        (ev) => {
          if (ev.type === 'running') {
            setCurrentStatus(String(ev.message ?? 'Đang chạy...'));
          } else if (ev.type === 'gt_done') {
            pushLog(String(ev.message ?? 'Đã xong chuẩn gốc'), 'ok');
            const partial: VerifyResponse = {
              dataset: ev.dataset as DatasetInfo,
              threshold_mode: ev.threshold_mode as 'minau' | 'topk',
              minau_used: (ev.minau_used as number | null) ?? null,
              k_used: (ev.k_used as number | null) ?? null,
              mingap: Number(ev.mingap),
              maxgap: Number(ev.maxgap),
              util: String(ev.util),
              ground_truth_engine: String(ev.ground_truth_engine),
              ground_truth_count: Number(ev.ground_truth_count),
              ground_truth_sha256: String(ev.ground_truth_sha256),
              ground_truth_ms: Number(ev.ground_truth_ms),
              ground_truth_wall_ms: Number(ev.ground_truth_wall_ms ?? 0),
              ground_truth_internal_ms: Number(ev.ground_truth_internal_ms ?? ev.ground_truth_ms ?? 0),
              ground_truth_peak_ws_mb: Number(ev.ground_truth_peak_ws_mb ?? 0),
              ground_truth_peak_commit_mb: Number(ev.ground_truth_peak_commit_mb ?? 0),
              ground_truth_cli_ram_mb: (ev.ground_truth_cli_ram_mb as number | null) ?? null,
              ground_truth_cli_command: String(ev.ground_truth_cli_command ?? ''),
              all_passed: true,
              reports: [],
            };
            setVerifyRes(partial);
          } else if (ev.type === 'report') {
            const rep = ev.report as VerifyModeReport;
            pushLog(String(ev.message ?? rep.label), rep.status === 'pass' ? 'ok' : rep.status === 'skipped' ? 'info' : 'err');
            setVerifyRes((prev) => {
              if (!prev) return prev;
              const nextReports = [...prev.reports, rep];
              const allPassed =
                nextReports.length > 0 &&
                nextReports.every((r) => r.status === 'pass' || r.status === 'skipped') &&
                nextReports.some((r) => r.status === 'pass');
              return { ...prev, all_passed: allPassed, reports: nextReports };
            });
            setActiveMode((prev) => prev ?? rep.mode);
          } else if (ev.type === 'done') {
            const finalRes = ev.result as VerifyResponse;
            setVerifyRes(finalRes);
            setActiveMode((prev) => prev ?? (finalRes.reports[0]?.mode ?? null));
            pushLog(String(ev.message ?? 'Hoàn tất'), finalRes.all_passed ? 'ok' : 'err');
          }
        }
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Lỗi kiểm chứng kết quả';
      setErrorMsg(msg);
      pushLog(msg, 'err');
    } finally {
      setIsRunning(false);
      setCurrentStatus('');
    }
  };

  const handleRunPaperEx5 = async () => {
    setIsRunning(true);
    setErrorMsg(null);
    setLogs([{ time: nowStr(), text: 'Đang chạy kiểm chứng Paper Example 5 (CTCTTG / CCTTGT)...', kind: 'running' }]);
    try {
      const res = await runPaperEx5Verify();
      setVerifyRes(res);
      setActiveMode(res.reports[0]?.mode ?? null);
      pushLog(`Hoàn tất Example 5: ${res.all_passed ? 'PASS' : 'FAIL'} (${res.ground_truth_count} mẫu)`, res.all_passed ? 'ok' : 'err');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Lỗi kiểm chứng Paper Example 5');
    } finally {
      setIsRunning(false);
    }
  };

  const selectedReport: VerifyModeReport | null = useMemo(() => {
    if (!verifyRes) return null;
    return verifyRes.reports.find((r) => r.mode === activeMode) ?? verifyRes.reports[0] ?? null;
  }, [verifyRes, activeMode]);

  const displayedDiffs = useMemo(() => {
    if (!selectedReport) return [];
    if (!onlyDiffs) return selectedReport.diffs;
    return selectedReport.diffs.filter((d) => d.status !== 'match');
  }, [selectedReport, onlyDiffs]);

  const exportDiffCsv = () => {
    if (!selectedReport || !verifyRes) return;
    const header = ['Motif', 'Status', 'GT_Rank', 'Target_Rank', 'GT_AU', 'Target_AU', 'AU_Diff', 'GT_Support', 'Target_Support'];
    const lines = [
      header.join(','),
      ...selectedReport.diffs.map((d) =>
        [
          `"${d.motif.replace(/"/g, '""')}"`,
          d.status,
          d.gt_rank ?? '',
          d.target_rank ?? '',
          d.gt_au !== null ? d.gt_au.toFixed(6) : '',
          d.target_au !== null ? d.target_au.toFixed(6) : '',
          d.au_diff !== null ? d.au_diff.toFixed(9) : '',
          d.gt_support ?? '',
          d.target_support ?? '',
        ].join(',')
      ),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `hanp_verify_${verifyRes.dataset.name}_${selectedReport.mode}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <section className="card">
        <div className="card-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <h2 className="card-title">
              <ShieldCheck size={16} color="#0d9488" />
              Kiểm chứng kết quả đầu ra khớp với bài toán gốc
            </h2>
            <div className="nav-tabs" style={{ padding: 2 }}>
              <button
                type="button"
                className={`nav-tab ${thresholdMode === 'minau' ? 'active' : ''}`}
                style={{ padding: '4px 10px', fontSize: 12 }}
                onClick={() => setThresholdMode('minau')}
              >
                So với HANP-Miner.exe gốc (MinAU)
              </button>
              <button
                type="button"
                className={`nav-tab ${thresholdMode === 'topk' ? 'active' : ''}`}
                style={{ padding: '4px 10px', fontSize: 12 }}
                onClick={() => setThresholdMode('topk')}
              >
                Top-K (k) & Đối chiếu gốc tại τ
              </button>
            </div>
            <span className="badge badge-teal">Chuẩn gốc mặc định: HANP-Miner.exe</span>
          </div>

          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setSelectedAlgos(['hanp_fast', 'topk_au_netgap', 'topk_au_dfom', 'topk_au_bound', 'topk_au_idx', 'topk_au_seq'])}
            >
              Tất cả nhóm AU
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setSelectedAlgos(['topk_au_netgap', 'topk_au_dfom', 'tnosp_full', 'lowram_netgap', 'lowram_full'])}
            >
              Top-K AU vs LowRAM
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setSelectedAlgos(targetAlgorithms.filter((a) => a.available).map((a) => a.id))}
            >
              Chọn tất cả
            </button>
            <button type="button" className="btn btn-sm" onClick={handleRunPaperEx5} disabled={isRunning}>
              <BookCheck size={14} /> Example 5 (Bài báo)
            </button>
          </div>
        </div>

        <form className="card-body" onSubmit={handleRunVerify} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1.8fr 0.8fr 0.7fr 0.7fr 1.1fr auto', gap: 10, alignItems: 'end' }}>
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
                <label className="field-label">Ngưỡng MinAU</label>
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
              <label className="field-label">Bảng trọng số (--util)</label>
              <input type="text" className="input mono" value={util} onChange={(e) => setUtil(e.target.value)} />
            </div>
            <div>
              <button type="submit" className="btn btn-primary" disabled={isRunning || selectedAlgos.length === 0} style={{ height: 35 }}>
                <ShieldCheck size={15} />
                {isRunning ? 'Đang kiểm chứng...' : 'Kiểm tra đối chiếu'}
              </button>
            </div>
          </div>

          <div>
            <span className="field-label">Chọn các thuật toán cần kiểm chứng (tự động so với HANP-Miner.exe gốc)</span>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 8 }}>
              {targetAlgorithms.map((algo) => {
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

      {verifyRes && (
        <>
          <div
            className="card card-body"
            style={{
              background: verifyRes.all_passed ? '#f0fdf4' : '#fef2f2',
              borderColor: verifyRes.all_passed ? '#86efac' : '#fecaca',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: 12,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              {verifyRes.all_passed ? (
                <CheckCircle2 size={24} color="#16a34a" />
              ) : (
                <XCircle size={24} color="#dc2626" />
              )}
              <div>
                <div style={{ fontWeight: 800, fontSize: 15, color: verifyRes.all_passed ? '#166534' : '#991b1b' }}>
                  {isRunning
                    ? 'Đang đối chiếu từng thuật toán với chuẩn gốc...'
                    : verifyRes.all_passed
                      ? 'PASS — Tất cả thuật toán được chọn đều khớp 100% với bài toán gốc!'
                      : 'FAIL — Phát hiện sai lệch ở ít nhất một thuật toán!'}
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                  Chuẩn đối chiếu: <strong>{verifyRes.ground_truth_engine}</strong> · Số mẫu gốc: <strong>{verifyRes.ground_truth_count}</strong> · Wall: <strong>{verifyRes.ground_truth_wall_ms.toFixed(2)} ms</strong> · CLI Internal: <strong>{verifyRes.ground_truth_internal_ms.toFixed(2)} ms</strong> · WS: <strong>{verifyRes.ground_truth_peak_ws_mb.toFixed(2)} MB</strong>{verifyRes.ground_truth_cli_ram_mb != null ? <> · CLI RAM: <strong>{verifyRes.ground_truth_cli_ram_mb.toFixed(2)} MB</strong></> : null} · Commit: <strong>{verifyRes.ground_truth_peak_commit_mb.toFixed(2)} MB</strong>
                </div>
                {verifyRes.ground_truth_cli_command && (
                  <div className="mono" style={{ fontSize: 11, color: 'var(--text-soft)', marginTop: 2 }}>
                    CLI chuẩn: {verifyRes.ground_truth_cli_command}
                  </div>
                )}
              </div>
            </div>
            <div className="mono" style={{ fontSize: 11, color: 'var(--text-soft)' }}>
              GT SHA-256: {verifyRes.ground_truth_sha256.slice(0, 16)}...
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 12 }}>
            {verifyRes.reports.map((rep) => {
              const isSelected = selectedReport?.mode === rep.mode;
              const pass = rep.status === 'pass';
              const skipped = rep.status === 'skipped';
              return (
                <button
                  key={rep.mode}
                  type="button"
                  onClick={() => setActiveMode(rep.mode)}
                  className="card card-body"
                  style={{
                    textAlign: 'left',
                    cursor: 'pointer',
                    borderColor: isSelected ? 'var(--primary)' : pass ? '#bbf7d0' : skipped ? '#fde68a' : '#fecaca',
                    boxShadow: isSelected ? '0 0 0 2px rgba(37,99,235,0.2)' : undefined,
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 6,
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%', gap: 6 }}>
                    <strong className="mono" style={{ fontSize: 12 }}>{rep.label}</strong>
                    <span
                      className="badge"
                      style={{
                        background: pass ? '#dcfce7' : skipped ? '#fef3c7' : '#fee2e2',
                        color: pass ? '#166534' : skipped ? '#92400e' : '#991b1b',
                      }}
                    >
                      {rep.status.toUpperCase()}
                    </span>
                  </div>
                  {skipped ? (
                    <div style={{ fontSize: 12, color: 'var(--text-soft)' }}>{rep.note}</div>
                  ) : (
                    <>
                      <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                        Khớp: <strong>{rep.matched_count}/{rep.gt_count}</strong> · Thiếu: <strong>{rep.missing_count}</strong> · Dư: <strong>{rep.extra_count}</strong> · Lệch: <strong>{rep.value_mismatch_count}</strong>
                      </div>
                      <div className="mono" style={{ fontSize: 11, color: 'var(--text-soft)' }}>
                        Max Δ={rep.max_au_diff} · Wall {rep.wall_ms.toFixed(2)} ms · CLI {rep.internal_ms.toFixed(2)} ms
                      </div>
                      <div className="mono" style={{ fontSize: 11, color: 'var(--text-soft)' }}>
                        WS {rep.peak_ws_mb.toFixed(2)} MB{rep.cli_ram_mb != null ? ` (CLI ${rep.cli_ram_mb.toFixed(2)})` : ''} · Commit {rep.peak_commit_mb.toFixed(2)} MB
                      </div>
                    </>
                  )}
                </button>
              );
            })}
          </div>

          {selectedReport && (
            <section className="card">
              <div className="card-header">
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                  <h3 className="card-title">Chi tiết từng mẫu — {selectedReport.label}</h3>
                  {selectedReport.target_sha256 && (
                    <span className="badge mono">Target SHA-256: {selectedReport.target_sha256.slice(0, 16)}...</span>
                  )}
                </div>
                <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                  <label style={{ fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                    <input type="checkbox" checked={onlyDiffs} onChange={(e) => setOnlyDiffs(e.target.checked)} />
                    Chỉ hiện mẫu sai lệch
                  </label>
                  <button type="button" className="btn btn-sm" onClick={exportDiffCsv} disabled={selectedReport.diffs.length === 0}>
                    <Download size={14} /> Xuất CSV đối chiếu
                  </button>
                </div>
              </div>
              <div style={{ padding: '8px 16px', background: 'var(--surface-alt)', borderBottom: '1px solid var(--border)', fontSize: 12, color: 'var(--text-muted)' }}>
                <div>{selectedReport.note}</div>
                {selectedReport.cli_command && (
                  <div className="mono" style={{ fontSize: 11, color: 'var(--text-soft)', marginTop: 3 }}>
                    CLI: {selectedReport.cli_command}
                  </div>
                )}
              </div>
              <div className="table-scroll" style={{ maxHeight: 420 }}>
                {displayedDiffs.length === 0 ? (
                  <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-soft)', fontSize: 13 }}>
                    {onlyDiffs ? 'Không có mẫu nào sai lệch — 100% trùng khớp!' : 'Không có mẫu nào trong ngưỡng này.'}
                  </div>
                ) : (
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Motif</th>
                        <th>Trạng thái</th>
                        <th style={{ textAlign: 'right' }}>Hạng gốc</th>
                        <th style={{ textAlign: 'right' }}>Hạng đích</th>
                        <th style={{ textAlign: 'right' }}>Giá trị gốc</th>
                        <th style={{ textAlign: 'right' }}>Giá trị đích</th>
                        <th style={{ textAlign: 'right' }}>|Δ|</th>
                        <th style={{ textAlign: 'right' }}>Support gốc</th>
                        <th style={{ textAlign: 'right' }}>Support đích</th>
                      </tr>
                    </thead>
                    <tbody>
                      {displayedDiffs.map((d, idx) => (
                        <tr key={`${d.motif}-${idx}`}>
                          <td className="mono" style={{ fontWeight: 700 }}>{d.motif}</td>
                          <td>
                            <span
                              className="badge"
                              style={{
                                background: d.status === 'match' ? '#dcfce7' : '#fee2e2',
                                color: d.status === 'match' ? '#166534' : '#991b1b',
                              }}
                            >
                              {d.status}
                            </span>
                          </td>
                          <td className="mono" style={{ textAlign: 'right' }}>{d.gt_rank ?? '—'}</td>
                          <td className="mono" style={{ textAlign: 'right' }}>{d.target_rank ?? '—'}</td>
                          <td className="mono" style={{ textAlign: 'right' }}>{d.gt_au !== null ? d.gt_au.toFixed(3) : '—'}</td>
                          <td className="mono" style={{ textAlign: 'right' }}>{d.target_au !== null ? d.target_au.toFixed(3) : '—'}</td>
                          <td className="mono" style={{ textAlign: 'right' }}>{d.au_diff !== null ? d.au_diff.toFixed(6) : '—'}</td>
                          <td className="mono" style={{ textAlign: 'right' }}>{d.gt_support ?? '—'}</td>
                          <td className="mono" style={{ textAlign: 'right' }}>{d.target_support ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
};
