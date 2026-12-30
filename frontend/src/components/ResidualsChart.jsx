import React from "react";
import { POSITION_COLORS, POSITIONS, signed } from "../format.js";

const PRICE_BANDS = [
  { label: "≤ £4.9m", lo: 0, hi: 50 },
  { label: "£5.0–5.9m", lo: 50, hi: 60 },
  { label: "£6.0–6.9m", lo: 60, hi: 70 },
  { label: "£7.0–7.9m", lo: 70, hi: 80 },
  { label: "£8.0m+", lo: 80, hi: Infinity },
];

function summarise(items) {
  if (items.length === 0) return null;
  const residuals = items.map((sample) => Number(sample.actual) - Number(sample.xp));
  const mean = residuals.reduce((sum, value) => sum + value, 0) / residuals.length;
  const mae = residuals.reduce((sum, value) => sum + Math.abs(value), 0) / residuals.length;
  return { n: items.length, mean, mae };
}

function ResidualRow({ label, dot, mean, mae, n, scale }) {
  const pct = scale > 0 ? (Math.abs(mean) / scale) * 50 : 0;
  const positive = mean >= 0;
  const width = mean === 0 ? 0 : Math.max(pct, 1.2);
  return (
    <div
      className="residual-row"
      title={`${label}: mean residual ${signed(mean, 2)} pts, MAE ${mae.toFixed(2)}, n=${n}`}
    >
      <span className="residual-label">
        {dot && <i className="legend-dot" style={{ background: dot }} />}
        {label}
      </span>
      <div className="residual-track">
        <span className="residual-zero" />
        <span
          className={`residual-bar ${positive ? "positive" : "negative"}`}
          style={{ width: `${width}%` }}
        />
      </div>
      <span className="residual-values">
        <strong className={positive ? "good" : "bad"}>{signed(mean, 2)}</strong>
        <span className="residual-meta">MAE {mae.toFixed(2)}</span>
        <span className="residual-meta">n {n}</span>
      </span>
    </div>
  );
}

export default function ResidualsChart({ samples }) {
  const positions = POSITIONS.map((position) => ({
    label: position,
    dot: POSITION_COLORS[position],
    stats: summarise(samples.filter((sample) => sample.position === position)),
  })).filter((group) => group.stats);

  const prices = PRICE_BANDS.map((band) => ({
    label: band.label,
    stats: summarise(
      samples.filter(
        (sample) => Number(sample.cost) >= band.lo && Number(sample.cost) < band.hi
      )
    ),
  })).filter((group) => group.stats);

  if (positions.length === 0 && prices.length === 0) {
    return <div className="chart-empty">No player-level samples yet.</div>;
  }

  const scale = Math.max(
    0.1,
    ...[...positions, ...prices].map((group) => Math.abs(group.stats.mean))
  );

  return (
    <div>
      <div className="residual-groups">
        <div className="residual-group">
          <h4>By position</h4>
          {positions.map((group) => (
            <ResidualRow
              key={group.label}
              label={group.label}
              dot={group.dot}
              {...group.stats}
              scale={scale}
            />
          ))}
        </div>
        <div className="residual-group">
          <h4>By price</h4>
          {prices.map((group) => (
            <ResidualRow
              key={group.label}
              label={group.label}
              {...group.stats}
              scale={scale}
            />
          ))}
        </div>
      </div>
      <p className="chart-note">
        Mean residual (actual − predicted) per group. Positive means the model under-predicted
        (bars right); negative means it over-predicted (bars left). MAE is shown alongside each
        bar.
      </p>
    </div>
  );
}
