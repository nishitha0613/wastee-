import React from 'react';
import ProgressBar from './ProgressBar';

export function ConfidenceMeter({ confidence = 0, label = 'AI Confidence' }) {
  const normalized = confidence > 1 ? confidence / 100 : confidence;
  const pct = Math.max(0, Math.min(100, Math.round(normalized * 100)));

  let color = 'var(--eco-500)';
  let tier = 'High';
  if (pct < 55) {
    color = 'var(--red-500)';
    tier = 'Low';
  } else if (pct < 75) {
    color = 'var(--amber-500)';
    tier = 'Moderate';
  }

  return (
    <div className="ui-confidence">
      <div className="ui-confidence-header">
        <span className="text-muted">{label}</span>
        <span style={{ color: 'var(--navy-900)', fontWeight: 700 }}>
          {pct}% · {tier}
        </span>
      </div>
      <ProgressBar value={pct} color={color} height={9} />
    </div>
  );
}

export default ConfidenceMeter;
