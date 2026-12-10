import React from 'react';
import { Check, X } from 'lucide-react';

const LIFECYCLE_STEPS = [
  { key: 'submitted', label: 'Submitted' },
  { key: 'accepted', label: 'Accepted' },
  { key: 'scheduled', label: 'Scheduled' },
  { key: 'collected', label: 'Collected' },
  { key: 'completed', label: 'Completed' },
];

export function Stepper({ status = 'submitted' }) {
  const normalized = String(status || 'submitted').toLowerCase();

  if (normalized === 'rejected') {
    return (
      <div className="ui-stepper" aria-label="Request rejected">
        <div className="ui-step done">
          <div className="ui-step-line" />
          <div className="ui-step-node">
            <Check size={14} />
          </div>
          <span className="ui-step-label">Submitted</span>
        </div>
        <div className="ui-step rejected">
          <div className="ui-step-node">
            <X size={14} />
          </div>
          <span className="ui-step-label" style={{ color: 'var(--red-700)' }}>
            Rejected
          </span>
        </div>
      </div>
    );
  }

  const activeIdx = Math.max(
    0,
    LIFECYCLE_STEPS.findIndex((s) => s.key === normalized)
  );

  return (
    <div className="ui-stepper" aria-label={`Status: ${normalized}`}>
      {LIFECYCLE_STEPS.map((step, idx) => {
        const isDone = idx < activeIdx || (normalized === 'completed' && idx === activeIdx);
        const isCurrent = idx === activeIdx && normalized !== 'completed';
        const stateClass = isDone ? 'done' : isCurrent ? 'current' : '';

        return (
          <div key={step.key} className={`ui-step ${stateClass}`}>
            {idx < LIFECYCLE_STEPS.length - 1 && (
              <div className={`ui-step-line ${idx < activeIdx ? 'done' : ''}`} />
            )}
            <div className="ui-step-node">
              {isDone ? <Check size={13} strokeWidth={2.6} /> : idx + 1}
            </div>
            <span className="ui-step-label">{step.label}</span>
          </div>
        );
      })}
    </div>
  );
}

export default Stepper;
