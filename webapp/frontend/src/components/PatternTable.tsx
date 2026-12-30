import React, { useMemo, useState } from 'react';
import { Download, Filter, Search, Trophy } from 'lucide-react';
import type { MiningConfig, PatternResult } from '../api';

interface PatternTableProps {
  patterns: PatternResult[];
  config: MiningConfig | null;
  selectedMotif: string | null;
  onSelectMotif: (pattern: PatternResult) => void;
}

const SymbolColored: React.FC<{ text: string }> = ({ text }) => (
  <span className="mono" style={{ letterSpacing: '0.06em' }}>
    {text.split('').map((ch, idx) => {
      const lc = ch.toLowerCase();
      const cls =
        lc === 'a' ? 'sym-a' : lc === 'c' ? 'sym-c' : lc === 'g' ? 'sym-g' : lc === 't' ? 'sym-t' : '';
      return (
        <span key={idx} className={cls}>
          {ch}
        </span>
      );
    })}
  </span>
);

export const PatternTable: React.FC<PatternTableProps> = ({
  patterns,
  config,
  selectedMotif,
  onSelectMotif,
}) => {
  const [search, setSearch] = useState('');
  const [minLen, setMinLen] = useState<string>('');
  const [maxLen, setMaxLen] = useState<string>('');
  const [minSupport, setMinSupport] = useState<string>('');
  const [minAu, setMinAu] = useState<string>('');

  // Keep miner rank ordering strictly intact even when rounded AU ties occur.
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const loLen = minLen === '' ? null : Number(minLen);
    const hiLen = maxLen === '' ? null : Number(maxLen);
    const loSupp = minSupport === '' ? null : Number(minSupport);
    const loAu = minAu === '' ? null : Number(minAu);

    return patterns.filter((p) => {
      if (q && !p.motif.toLowerCase().includes(q)) return false;
      if (loLen !== null && !Number.isNaN(loLen) && p.length < loLen) return false;
      if (hiLen !== null && !Number.isNaN(hiLen) && p.length > hiLen) return false;
      if (loSupp !== null && !Number.isNaN(loSupp) && p.support < loSupp) return false;
      if (loAu !== null && !Number.isNaN(loAu) && p.au < loAu) return false;
      return true;
    });
  }, [patterns, search, minLen, maxLen, minSupport, minAu]);

  const handleExportCsv = () => {
    if (filtered.length === 0) return;
    const header = ['Rank', 'Motif', 'AU_Display', 'AU_Exact', 'Support', 'Length'];
    const lines = [
      header.join(','),
      ...filtered.map((p) =>
        [
          p.rank,
          `"${p.motif.replace(/"/g, '""')}"`,
          p.au_display.toFixed(3),
          p.au.toFixed(9),
          p.support,
          p.length,
        ].join(',')
      ),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const dsName = config?.dataset_id?.replace(/[^a-zA-Z0-9._-]/g, '_') ?? 'dataset';
    const paramTag =
      config?.threshold_mode === 'minau'
        ? `minau${config.minau ?? ''}`
        : `k${config?.k ?? filtered.length}`;
    a.download = `hanp_${dsName}_${paramTag}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="card">
      <div className="card-header">
        <h2 className="card-title">
          <Trophy size={16} color="#d97706" />
          {config?.threshold_mode === 'minau' ? 'Bảng kết quả HANP (MinAU)' : 'Bảng kết quả Top-K'}
          <span className="badge badge-primary">
            {filtered.length} / {patterns.length}
          </span>
        </h2>
        <button
          type="button"
          className="btn btn-sm"
          onClick={handleExportCsv}
          disabled={filtered.length === 0}
          title="Xuất bảng kết quả hiện tại ra CSV (giữ nguyên thứ hạng từ miner)"
        >
          <Download size={14} />
          Xuất CSV
        </button>
      </div>

      <div style={{ padding: '10px 14px', borderBottom: '1px solid var(--border)', display: 'flex', flexDirection: 'column', gap: 8 }}>
        <div style={{ position: 'relative' }}>
          <Search
            size={14}
            style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-soft)' }}
          />
          <input
            type="text"
            className="input"
            style={{ paddingLeft: 30 }}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Tìm theo motif (ví dụ: tt, acg)..."
          />
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 6, alignItems: 'center' }}>
          <input
            type="number"
            className="input"
            placeholder="Độ dài ≥"
            min={1}
            value={minLen}
            onChange={(e) => setMinLen(e.target.value)}
            title="Lọc độ dài tối thiểu"
          />
          <input
            type="number"
            className="input"
            placeholder="Độ dài ≤"
            min={1}
            value={maxLen}
            onChange={(e) => setMaxLen(e.target.value)}
            title="Lọc độ dài tối đa"
          />
          <input
            type="number"
            className="input"
            placeholder="Supp ≥"
            min={0}
            value={minSupport}
            onChange={(e) => setMinSupport(e.target.value)}
            title="Lọc support tối thiểu"
          />
          <input
            type="number"
            className="input"
            placeholder="AU ≥"
            step="any"
            value={minAu}
            onChange={(e) => setMinAu(e.target.value)}
            title="Lọc AU tối thiểu"
          />
        </div>
        {(search || minLen || maxLen || minSupport || minAu) && (
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 12 }}>
            <span style={{ color: 'var(--text-soft)', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
              <Filter size={12} /> Đang lọc theo thứ hạng gốc của miner
            </span>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                setSearch('');
                setMinLen('');
                setMaxLen('');
                setMinSupport('');
                setMinAu('');
              }}
            >
              Xóa lọc
            </button>
          </div>
        )}
      </div>

      <div className="table-scroll">
        {patterns.length === 0 ? (
          <div style={{ padding: 28, textAlign: 'center', color: 'var(--text-soft)', fontSize: 13 }}>
            {config
              ? `Không có motif nào đạt ngưỡng ${
                  config.threshold_mode === 'minau' ? `minau = ${config.minau}` : `k = ${config.k}`
                }.`
              : <>Chọn dữ liệu và nhấn <strong>Chạy HANP-Miner</strong> để xem kết quả.</>}
          </div>
        ) : filtered.length === 0 ? (
          <div style={{ padding: 28, textAlign: 'center', color: 'var(--text-soft)', fontSize: 13 }}>
            Không có motif nào khớp bộ lọc.
          </div>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th style={{ width: 58 }}>Hạng</th>
                <th>Motif</th>
                <th style={{ textAlign: 'right' }}>AU</th>
                <th style={{ textAlign: 'right' }}>Support</th>
                <th style={{ textAlign: 'right' }}>Dài</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((p) => {
                const isSelected = p.motif === selectedMotif;
                return (
                  <tr
                    key={`${p.rank}-${p.motif}`}
                    className={isSelected ? 'selected' : ''}
                    onClick={() => onSelectMotif(p)}
                  >
                    <td>
                      <span className={`badge ${p.rank <= 3 ? 'badge-amber' : ''}`}>
                        #{p.rank}
                      </span>
                    </td>
                    <td>
                      <SymbolColored text={p.motif} />
                    </td>
                    <td
                      className="mono"
                      style={{ textAlign: 'right', fontWeight: 600 }}
                      title={`AU chính xác: ${p.au.toFixed(9)}`}
                    >
                      {p.au_display.toFixed(3)}
                    </td>
                    <td className="mono" style={{ textAlign: 'right' }}>
                      {p.support.toLocaleString()}
                    </td>
                    <td className="mono" style={{ textAlign: 'right', color: 'var(--text-soft)' }}>
                      {p.length}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
};
