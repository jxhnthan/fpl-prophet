import React, { useState } from "react";
import { niceStep } from "../format.js";
import { useElementWidth } from "../useElementWidth.js";

const METRICS = [
  {
    key: "mae",
    label: "MAE",
    hint: "Mean absolute error (points)",
    color: "#c96442",
    digits: 2,
  },
  {
    key: "rmse",
    label: "RMSE",
    hint: "Root mean squared error (points)",
    color: "#b45309",
    digits: 2,
  },
  {
    key: "spearman",
    label: "Spearman ρ",
    hint: "Rank correlation, predicted vs actual",
    color: "#2563eb",
    digits: 2,
  },
  {
    key: "top20_actual",
    label: "Top-20 avg pts",
    hint: "Actual points of the model's top-20 picks",
    color: "#0f7b4f",
    digits: 1,
  },
];

const HEIGHT = 124;
const PAD = { top: 14, right: 16, bottom: 26, left: 40 };

function makeScale(values) {
  const min = Math.min(...values);
  const max = Math.max(...values);
  if (max === min) {
    const pad = Math.max(0.1, Math.abs(max) * 0.1);
    return { min: min - pad, max: max + pad, ticks: [min - pad, max + pad] };
  }
  const step = niceStep((max - min) / 3);
  const lo = Math.floor(min / step) * step;
  const hi = Math.ceil(max / step) * step;
  const ticks = [];
  for (let value = lo; value <= hi + step * 1e-9; value += step) {
    ticks.push(Math.round(value * 1e6) / 1e6);
  }
  if (ticks.length < 2) ticks.push(hi);
  return { min: ticks[0], max: ticks[ticks.length - 1], ticks };
}

function TrendCard({ metric, gameweeks }) {
  const [containerRef, width] = useElementWidth(420);
  const [hover, setHover] = useState(null);

  const points = gameweeks
    .filter(
      (gw) =>
        gw[metric.key] !== null &&
        gw[metric.key] !== undefined &&
        Number.isFinite(Number(gw[metric.key]))
    )
    .map((gw) => ({
      gameweek: gw.gameweek,
      value: Number(gw[metric.key]),
      retrospective: Boolean(gw.retrospective),
    }));

  if (points.length === 0) {
    return (
      <div className="trend-card">
        <div className="trend-head">
          <span className="trend-label" title={metric.hint}>
            {metric.label}
          </span>
        </div>
        <p className="muted">No data yet.</p>
      </div>
    );
  }

  const scale = makeScale(points.map((point) => point.value));
  const plotW = width - PAD.left - PAD.right;
  const plotH = HEIGHT - PAD.top - PAD.bottom;
  const x = (index) =>
    points.length === 1
      ? PAD.left + plotW / 2
      : PAD.left + (index * plotW) / (points.length - 1);
  const y = (value) =>
    PAD.top + plotH - ((value - scale.min) / (scale.max - scale.min || 1)) * plotH;

  const hovered = hover !== null && hover < points.length ? points[hover] : null;
  const shown = hovered || points[points.length - 1];

  const maxLabels = Math.max(3, Math.floor(plotW / 42));
  const labelEvery = Math.max(1, Math.ceil(points.length / maxLabels));
  const labelIndices = new Set();
  for (let i = 0; i < points.length; i += labelEvery) labelIndices.add(i);
  const lastIndex = points.length - 1;
  if (!labelIndices.has(lastIndex)) {
    const previous = lastIndex - (lastIndex % labelEvery);
    if (lastIndex - previous < labelEvery) labelIndices.delete(previous);
    labelIndices.add(lastIndex);
  }

  const handleMove = (event) => {
    const rect = event.currentTarget.getBoundingClientRect();
    const px = ((event.clientX - rect.left) / rect.width) * width;
    let best = 0;
    let bestDistance = Infinity;
    points.forEach((_, index) => {
      const distance = Math.abs(x(index) - px);
      if (distance < bestDistance) {
        bestDistance = distance;
        best = index;
      }
    });
    setHover(best);
  };

  return (
    <div className="trend-card" ref={containerRef}>
      <div className="trend-head">
        <span className="trend-label" title={metric.hint}>
          {metric.label}
        </span>
        <span className="trend-value">
          GW{shown.gameweek}: <strong>{shown.value.toFixed(metric.digits)}</strong>
          {shown.retrospective && <span className="trend-flag">post-hoc</span>}
        </span>
      </div>

      <div className="chart" onMouseLeave={() => setHover(null)}>
        <svg
          viewBox={`0 0 ${width} ${HEIGHT}`}
          role="img"
          aria-label={`${metric.label} by gameweek`}
          onMouseMove={handleMove}
        >
          {scale.ticks.map((tick) => (
            <g key={tick}>
              <line
                x1={PAD.left}
                x2={width - PAD.right}
                y1={y(tick)}
                y2={y(tick)}
                stroke="#f0f0ee"
                strokeWidth="1"
              />
              <text
                x={PAD.left - 8}
                y={y(tick) + 3.5}
                textAnchor="end"
                fontSize="10"
                fill="#8a8a8a"
              >
                {tick.toFixed(metric.digits === 2 && Math.abs(tick) >= 10 ? 1 : metric.digits)}
              </text>
            </g>
          ))}

          <line
            x1={PAD.left}
            x2={width - PAD.right}
            y1={PAD.top + plotH}
            y2={PAD.top + plotH}
            stroke="#d9d9d6"
            strokeWidth="1"
          />

          {points.length > 1 && (
            <polyline
              fill="none"
              stroke={metric.color}
              strokeWidth="2"
              strokeLinejoin="round"
              strokeLinecap="round"
              points={points.map((point, index) => `${x(index)},${y(point.value)}`).join(" ")}
            />
          )}

          {hovered && (
            <line
              x1={x(hover)}
              x2={x(hover)}
              y1={PAD.top}
              y2={PAD.top + plotH}
              stroke="#d9d9d6"
              strokeWidth="1"
              strokeDasharray="3 3"
            />
          )}

          {points.map((point, index) => {
            const active = hover === index;
            const r = active ? 5 : 3.8;
            return (
              <circle
                key={point.gameweek}
                cx={x(index)}
                cy={y(point.value)}
                r={r}
                fill={point.retrospective ? "#ffffff" : metric.color}
                stroke={metric.color}
                strokeWidth={point.retrospective ? 2 : 1.5}
              >
                <title>{`GW${point.gameweek}: ${point.value.toFixed(metric.digits)}`}</title>
              </circle>
            );
          })}

          {points.map((point, index) =>
            labelIndices.has(index) ? (
              <text
                key={`label-${point.gameweek}`}
                x={x(index)}
                y={HEIGHT - 8}
                textAnchor="middle"
                fontSize="10.5"
                fill={hover === index ? "#1f1f1f" : "#8a8a8a"}
                fontWeight={hover === index ? 600 : 400}
              >
                GW{point.gameweek}
              </text>
            ) : null
          )}
        </svg>
      </div>
    </div>
  );
}

export default function AccuracyTrends({ gameweeks }) {
  const hasRetrospective = gameweeks.some((gw) => gw.retrospective);
  return (
    <div>
      <div className="trend-grid">
        {METRICS.map((metric) => (
          <TrendCard key={metric.key} metric={metric} gameweeks={gameweeks} />
        ))}
      </div>
      {hasRetrospective && (
        <p className="chart-note">
          Hollow markers are post-hoc snapshots recorded after the deadline (projection had
          hindsight).
        </p>
      )}
    </div>
  );
}
