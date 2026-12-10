import React from 'react';

const STATUS_MAP = {
  submitted: { label: 'Submitted', tone: 'amber' },
  pending: { label: 'Submitted', tone: 'amber' },
  accepted: { label: 'Accepted', tone: 'blue' },
  scheduled: { label: 'Scheduled', tone: 'purple' },
  collected: { label: 'Collected', tone: 'coral' },
  completed: { label: 'Completed', tone: 'eco' },
  rejected: { label: 'Rejected', tone: 'red' },
  approved: { label: 'Approved', tone: 'eco' },
  active: { label: 'Active', tone: 'eco' },
  inactive: { label: 'Inactive', tone: 'red' },
  admin: { label: 'Admin', tone: 'navy' },
  user: { label: 'Citizen', tone: 'blue' },
  identified: { label: 'AI Scanned', tone: 'eco' },
};

export function Badge({ children, tone = 'navy', dot = false, className = '', ...props }) {
  return (
    <span className={`ui-pill ui-pill-${tone} ${className}`.trim()} {...props}>
      {dot && <span className="ui-pill-dot" aria-hidden="true" />}
      {children}
    </span>
  );
}

export function StatusPill({ status, label, dot = true, className = '', ...props }) {
  const key = String(status || 'submitted').toLowerCase();
  const config = STATUS_MAP[key] || { label: status || 'Unknown', tone: 'navy' };
  return (
    <Badge tone={config.tone} dot={dot} className={className} {...props}>
      {label || config.label}
    </Badge>
  );
}

export default StatusPill;
