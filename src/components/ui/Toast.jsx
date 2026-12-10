import React from 'react';
import { CheckCircle2, AlertCircle, Info, X } from 'lucide-react';

export function Toast({ message, type = 'info', onClose }) {
  if (!message) return null;

  const Icon = type === 'success' ? CheckCircle2 : type === 'error' ? AlertCircle : Info;
  const iconColor =
    type === 'success' ? '#4ADE80' : type === 'error' ? '#F68779' : '#F68779';

  return (
    <div className={`ui-toast ui-toast-${type}`} role="status" aria-live="polite">
      <Icon size={18} style={{ color: iconColor, flexShrink: 0 }} aria-hidden="true" />
      <span style={{ flex: 1 }}>{message}</span>
      {onClose && (
        <button
          type="button"
          onClick={onClose}
          aria-label="Dismiss notification"
          style={{
            color: 'var(--text-on-navy-muted)',
            display: 'flex',
            alignItems: 'center',
          }}
        >
          <X size={16} />
        </button>
      )}
    </div>
  );
}

export default Toast;
