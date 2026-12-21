import React from 'react';

export default function RegimeLabel({label}) {
  const [paradigm, setting] = label.split(' · ');
  if (!setting) return label;
  return <span className="regime-label">{paradigm}<span> · </span><span>{setting}</span></span>;
}
