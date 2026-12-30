import React, { useEffect, useRef } from 'react';
import { Terminal } from 'lucide-react';

export interface LiveLogEntry {
  time: string;
  text: string;
  kind: 'info' | 'running' | 'ok' | 'err';
}

interface LiveLogPanelProps {
  isRunning: boolean;
  currentStatus: string;
  logs: LiveLogEntry[];
}

export const LiveLogPanel: React.FC<LiveLogPanelProps> = ({
  isRunning,
  currentStatus,
  logs,
}) => {
  const boxRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (boxRef.current) {
      boxRef.current.scrollTop = boxRef.current.scrollHeight;
    }
  }, [logs.length, currentStatus]);

  if (!isRunning && logs.length === 0) return null;

  return (
    <section className="card" style={{ overflow: 'hidden' }}>
      <div
        className="card-header"
        style={{
          background: isRunning ? '#eff6ff' : 'var(--surface-alt)',
          padding: '9px 14px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Terminal size={15} color={isRunning ? '#2563eb' : '#475569'} />
          <strong style={{ fontSize: 13 }}>
            {isRunning ? currentStatus || 'Đang chạy tuần tự...' : 'Nhật ký thực thi tuần tự'}
          </strong>
        </div>
        <span className={`badge ${isRunning ? 'badge-primary' : 'badge-teal'}`}>
          {isRunning ? 'Đang chạy từng tiến trình 1 (tuần tự)' : `Hoàn tất (${logs.length} dòng)`}
        </span>
      </div>

      <div
        ref={boxRef}
        className="mono"
        style={{
          maxHeight: 170,
          overflowY: 'auto',
          background: '#0f172a',
          color: '#e2e8f0',
          padding: '10px 14px',
          fontSize: 12,
          lineHeight: 1.55,
          display: 'flex',
          flexDirection: 'column',
          gap: 2,
        }}
      >
        {logs.map((entry, idx) => {
          const color =
            entry.kind === 'ok'
              ? '#4ade80'
              : entry.kind === 'err'
                ? '#f87171'
                : entry.kind === 'running'
                  ? '#60a5fa'
                  : '#cbd5e1';
          return (
            <div key={idx} style={{ color }}>
              <span style={{ color: '#64748b', marginRight: 8 }}>[{entry.time}]</span>
              {entry.text}
            </div>
          );
        })}
        {isRunning && currentStatus && (
          <div style={{ color: '#93c5fd', fontWeight: 700 }}>
            ⏳ {currentStatus}
          </div>
        )}
      </div>
    </section>
  );
};
