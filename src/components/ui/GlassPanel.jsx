import React from 'react';

export function GlassPanel({ children, className = '', padding = true, ...props }) {
  return (
    <div
      className={`ui-glass-panel ${padding ? 'ui-card-padded' : ''} ${className}`.trim()}
      {...props}
    >
      {children}
    </div>
  );
}

export function Card({ children, variant = 'default', padding = true, className = '', ...props }) {
  const base = variant === 'navy' ? 'ui-card-navy' : 'ui-card';
  return (
    <div
      className={`${base} ${padding ? 'ui-card-padded' : ''} ${className}`.trim()}
      {...props}
    >
      {children}
    </div>
  );
}

export default GlassPanel;
