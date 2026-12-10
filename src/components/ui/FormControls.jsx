import React, { useId } from 'react';

export function Input({
  label,
  required = false,
  error,
  hint,
  icon: Icon,
  className = '',
  id,
  ...props
}) {
  const autoId = useId();
  const fieldId = id || autoId;

  return (
    <div className="ui-field">
      {label && (
        <label className="ui-label" htmlFor={fieldId}>
          <span>{label}</span>
          {required && <span className="ui-label-req" aria-hidden="true">*</span>}
        </label>
      )}
      <div className="ui-input-wrap">
        {Icon && (
          <span className="ui-input-icon" aria-hidden="true">
            <Icon size={16} />
          </span>
        )}
        <input
          id={fieldId}
          className={`ui-input ${Icon ? 'ui-input-has-icon' : ''} ${error ? 'ui-input-error' : ''} ${className}`.trim()}
          aria-invalid={Boolean(error)}
          {...props}
        />
      </div>
      {error && <span className="ui-field-error" role="alert">{error}</span>}
      {!error && hint && <span className="ui-field-hint">{hint}</span>}
    </div>
  );
}

export function Select({
  label,
  required = false,
  error,
  hint,
  options = [],
  children,
  className = '',
  id,
  ...props
}) {
  const autoId = useId();
  const fieldId = id || autoId;

  return (
    <div className="ui-field">
      {label && (
        <label className="ui-label" htmlFor={fieldId}>
          <span>{label}</span>
          {required && <span className="ui-label-req" aria-hidden="true">*</span>}
        </label>
      )}
      <select
        id={fieldId}
        className={`ui-select ${error ? 'ui-input-error' : ''} ${className}`.trim()}
        aria-invalid={Boolean(error)}
        {...props}
      >
        {children ||
          options.map((opt) =>
            typeof opt === 'string' ? (
              <option key={opt} value={opt}>
                {opt}
              </option>
            ) : (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            )
          )}
      </select>
      {error && <span className="ui-field-error" role="alert">{error}</span>}
      {!error && hint && <span className="ui-field-hint">{hint}</span>}
    </div>
  );
}

export function Textarea({
  label,
  required = false,
  error,
  hint,
  className = '',
  id,
  rows = 3,
  ...props
}) {
  const autoId = useId();
  const fieldId = id || autoId;

  return (
    <div className="ui-field">
      {label && (
        <label className="ui-label" htmlFor={fieldId}>
          <span>{label}</span>
          {required && <span className="ui-label-req" aria-hidden="true">*</span>}
        </label>
      )}
      <textarea
        id={fieldId}
        rows={rows}
        className={`ui-textarea ${error ? 'ui-input-error' : ''} ${className}`.trim()}
        aria-invalid={Boolean(error)}
        {...props}
      />
      {error && <span className="ui-field-error" role="alert">{error}</span>}
      {!error && hint && <span className="ui-field-hint">{hint}</span>}
    </div>
  );
}

export function DatePicker({ type = 'date', ...props }) {
  return <Input type={type} {...props} />;
}

export default Input;
