import React from 'react';

export function Skeleton({ width = '100%', height = 16, borderRadius = 10, style = {} }) {
  return (
    <div
      className="ui-skeleton"
      aria-hidden="true"
      style={{
        width,
        height,
        borderRadius,
        ...style,
      }}
    />
  );
}

export default Skeleton;
