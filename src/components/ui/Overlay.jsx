import React, { useEffect } from 'react';
import { X } from 'lucide-react';

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  children,
  footer,
  size = 'md',
}) {
  useEffect(() => {
    if (!open) return undefined;
    const handleKey = (e) => {
      if (e.key === 'Escape' && onClose) onClose();
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="ui-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={typeof title === 'string' ? title : 'Dialog'}
      onClick={onClose}
    >
      <div
        className={`ui-modal ${size === 'lg' ? 'ui-modal-lg' : ''}`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="ui-modal-header">
          <div>
            {title && <h3 style={{ fontSize: '1.15rem', fontWeight: 700 }}>{title}</h3>}
            {subtitle && (
              <p className="text-muted" style={{ fontSize: '0.84rem', marginTop: '0.2rem' }}>
                {subtitle}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            style={{
              width: 34,
              height: 34,
              borderRadius: '10px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              background: 'var(--cream-200)',
              color: 'var(--navy-900)',
            }}
          >
            <X size={18} />
          </button>
        </div>
        <div className="ui-modal-body">{children}</div>
        {footer && <div className="ui-modal-footer">{footer}</div>}
      </div>
    </div>
  );
}

export function Drawer({
  open,
  onClose,
  title,
  subtitle,
  children,
  footer,
}) {
  useEffect(() => {
    if (!open) return undefined;
    const handleKey = (e) => {
      if (e.key === 'Escape' && onClose) onClose();
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="ui-drawer-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={typeof title === 'string' ? title : 'Details Drawer'}
      onClick={onClose}
    >
      <aside className="ui-drawer" onClick={(e) => e.stopPropagation()}>
        <div className="ui-modal-header">
          <div>
            {title && <h3 style={{ fontSize: '1.15rem', fontWeight: 700 }}>{title}</h3>}
            {subtitle && (
              <p className="text-muted" style={{ fontSize: '0.84rem', marginTop: '0.2rem' }}>
                {subtitle}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close drawer"
            style={{
              width: 34,
              height: 34,
              borderRadius: '10px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              background: 'var(--cream-200)',
              color: 'var(--navy-900)',
            }}
          >
            <X size={18} />
          </button>
        </div>
        <div className="ui-drawer-body">{children}</div>
        {footer && <div className="ui-modal-footer">{footer}</div>}
      </aside>
    </div>
  );
}

export default Modal;
