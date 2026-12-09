import React from "react";

/**
 * Lightweight inline SVG flow-rate sparkline with target reference dashed line.
 */
export function Sparkline({ rates = [], target = 125, isAlert = false }) {
  const width = 140;
  const height = 34;

  const data = rates.length >= 2 ? rates : [target, target];
  const minVal = Math.min(0, ...data, target * 0.6);
  const maxVal = Math.max(target * 1.4, ...data, 10);
  const range = maxVal - minVal || 1;

  const toX = (idx) => (idx / (data.length - 1)) * width;
  const toY = (val) => height - 3 - ((val - minVal) / range) * (height - 6);

  const points = data.map((v, i) => `${toX(i).toFixed(1)},${toY(v).toFixed(1)}`).join(" ");
  const targetY = toY(target).toFixed(1);
  const strokeColor = isAlert ? "#ef4444" : "#0284c7";

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="h-9 w-full overflow-visible">
      <line
        x1="0"
        y1={targetY}
        x2={width}
        y2={targetY}
        stroke="#94a3b8"
        strokeWidth="1"
        strokeDasharray="3 3"
        strokeOpacity="0.65"
      />
      <polyline
        fill="none"
        stroke={strokeColor}
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={points}
      />
      <circle
        cx={toX(data.length - 1)}
        cy={toY(data[data.length - 1])}
        r="2.6"
        fill={strokeColor}
      />
    </svg>
  );
}
