import React from 'react';

export function ProgressBar({ value = 0, max = 100, color = 'var(--coral-500)', height = 10 }) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100));
  return (
    <div
      className="ui-progress-track"
      style={{ height }}
      role="progressbar"
      aria-valuenow={Math.round(pct)}
      aria-valuemin={0}
      aria-valuemax={100}
    >
      <div
        className="ui-progress-fill"
        style={{
          width: `${pct}%`,
          background: color,
        }}
      />
    </div>
  );
}

export default ProgressBar;
