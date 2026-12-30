import React, { useMemo, useRef, useState } from "react";
import { niceStep, signed } from "../format.js";
import { useElementWidth } from "../useElementWidth.js";

const HEIGHT = 330;
const PAD = { top: 22, right: 24, bottom: 46, left: 48 };
const EDGES = [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 8, Infinity];

function bucketLabel(lo, hi) {
  if (hi === Infinity) return `${lo}+`;
  return `${lo}–${hi}`;
}

function buildBuckets(samples) {
  const buckets = [];
  for (let i = 0; i < EDGES.length - 1; i += 1) {
    const lo = EDGES[i];
    const hi = EDGES[i + 1];
    const items = samples.filter((sample) => {
      const xp = Number(sample.xp);
      return xp >= lo && (hi === Infinity || xp < hi);
    });
    if (items.length === 0) continue;
    const n = items.length;
    const meanXp = items.reduce((sum, sample) => sum + Number(sample.xp), 0) / n;
    const meanActual = items.reduce((sum, sample) => sum + Number(sample.actual), 0) / n;
    const variance =
      items.reduce((sum, sample) => sum + (Number(sample.actual) - meanActual) ** 2, 0) / n;
    buckets.push({
      label: bucketLabel(lo, hi),
      n,
      meanXp,
      meanActual,
      se: Math.sqrt(variance) / Math.sqrt(n),
    });
  }
  return buckets;
}

export default function CalibrationChart({ samples }) {
  const [containerRef, width] = useElementWidth(960);
  const svgRef = useRef(null);
  const [hover, setHover] = useState(null);

  const buckets = useMemo(() => buildBuckets(samples), [samples]);

  if (buckets.length === 0) {
    return <div className="chart-empty">No player-level samples yet.</div>;
  }

  const maxX = Math.max(1, ...buckets.map((bucket) => bucket.meanXp));
  const maxY = Math.max(1, ...buckets.map((bucket) => bucket.meanActual + bucket.se));
  const xMax = Math.max(6, Math.ceil(maxX * 2) / 2);
  const yMax = Math.max(6, Math.ceil(maxY));
  const plotW = width - PAD.left - PAD.right;
  const plotH = HEIGHT - PAD.top - PAD.bottom;
  const x = (value) => PAD.left + (value / xMax) * plotW;
  const y = (value) => PAD.top + plotH - (value / yMax) * plotH;

  const xStep = niceStep(xMax / 6);
  const yStep = niceStep(yMax / 5);
  const xTicks = [];
  for (let value = 0; value <= xMax + 1e-9; value += xStep) {
    xTicks.push(Math.round(value * 100) / 100);
  }
  const yTicks = [];
  for (let value = 0; value <= yMax + 1e-9; value += yStep) {
    yTicks.push(Math.round(value * 100) / 100);
  }
  const diagMax = Math.min(xMax, yMax);

  const handleMove = (event) => {
    const svg = svgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const px = ((event.clientX - rect.left) / rect.width) * width;
    const py = ((event.clientY - rect.top) / rect.height) * HEIGHT;
    let best = null;
    let bestDistance = Infinity;
    for (const bucket of buckets) {
      const distance = Math.hypot(x(bucket.meanXp) - px, y(bucket.meanActual) - py);
      if (distance < bestDistance) {
        bestDistance = distance;
        best = bucket;
      }
    }
    setHover(bestDistance <= 20 ? best : null);
  };

  let tooltipStyle = null;
  if (hover) {
    const hoverX = x(hover.meanXp);
    const hoverY = y(hover.meanActual);
    const tx = hoverX < 180 ? "0px" : hoverX > width - 180 ? "-100%" : "-50%";
    const ty = hoverY < 150 ? "14px" : "calc(-100% - 14px)";
    tooltipStyle = {
      left: `${hoverX}px`,
      top: `${hoverY}px`,
      transform: `translate(${tx}, ${ty})`,
    };
  }

  const points = buckets.map((bucket) => `${x(bucket.meanXp)},${y(bucket.meanActual)}`).join(" ");

  return (
    <div ref={containerRef}>
      <div className="chart" onMouseLeave={() => setHover(null)}>
        <svg
          ref={svgRef}
          viewBox={`0 0 ${width} ${HEIGHT}`}
          role="img"
          aria-label="Calibration curve: predicted versus actual points by prediction bucket"
          onMouseMove={handleMove}
        >
          {yTicks.map((value) => (
            <g key={`y-${value}`}>
              <line
                x1={PAD.left}
                x2={width - PAD.right}
                y1={y(value)}
                y2={y(value)}
                stroke="#f0f0ee"
                strokeWidth="1"
              />
              <text
                x={PAD.left - 10}
                y={y(value) + 4}
                textAnchor="end"
                fontSize="11.5"
                fill="#8a8a8a"
              >
                {value}
              </text>
            </g>
          ))}
          {xTicks.map((value) => (
            <g key={`x-${value}`}>
              <line
                x1={x(value)}
                x2={x(value)}
                y1={PAD.top}
                y2={PAD.top + plotH}
                stroke="#f5f5f3"
                strokeWidth="1"
              />
              <text
                x={x(value)}
                y={PAD.top + plotH + 18}
                textAnchor="middle"
                fontSize="11.5"
                fill="#8a8a8a"
              >
                {value}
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

          <line
            x1={x(0)}
            y1={y(0)}
            x2={x(diagMax)}
            y2={y(diagMax)}
            stroke="#bdbdb9"
            strokeDasharray="5 5"
            strokeWidth="1"
          />
          <text
            x={x(diagMax) - 4}
            y={y(diagMax) + 14}
            textAnchor="end"
            fontSize="11"
            fill="#8a8a8a"
          >
            perfect calibration
          </text>

          {buckets.length > 1 && (
            <polyline
              fill="none"
              stroke="#111827"
              strokeWidth="2"
              strokeLinejoin="round"
              strokeLinecap="round"
              points={points}
            />
          )}

          {buckets.map((bucket) => {
            const active = hover === bucket;
            return (
              <g key={bucket.label}>
                <line
                  x1={x(bucket.meanXp)}
                  x2={x(bucket.meanXp)}
                  y1={y(bucket.meanActual + bucket.se)}
                  y2={y(bucket.meanActual - bucket.se)}
                  stroke="#6b7280"
                  strokeWidth="1"
                />
                <line
                  x1={x(bucket.meanXp) - 3}
                  x2={x(bucket.meanXp) + 3}
                  y1={y(bucket.meanActual + bucket.se)}
                  y2={y(bucket.meanActual + bucket.se)}
                  stroke="#6b7280"
                  strokeWidth="1"
                />
                <line
                  x1={x(bucket.meanXp) - 3}
                  x2={x(bucket.meanXp) + 3}
                  y1={y(bucket.meanActual - bucket.se)}
                  y2={y(bucket.meanActual - bucket.se)}
                  stroke="#6b7280"
                  strokeWidth="1"
                />
                <circle
                  cx={x(bucket.meanXp)}
                  cy={y(bucket.meanActual)}
                  r={active ? 6 : 4.5}
                  fill={active ? "#c96442" : "#111827"}
                  stroke="#ffffff"
                  strokeWidth="2"
                />
              </g>
            );
          })}

          <text
            x={PAD.left + plotW / 2}
            y={HEIGHT - 6}
            textAnchor="middle"
            fontSize="11.5"
            fill="#8a8a8a"
          >
            Mean predicted xPts
          </text>
          <text
            x={14}
            y={PAD.top + plotH / 2}
            transform={`rotate(-90 14 ${PAD.top + plotH / 2})`}
            textAnchor="middle"
            fontSize="11.5"
            fill="#8a8a8a"
          >
            Mean actual points
          </text>
        </svg>

        {hover && (
          <div className="chart-tooltip accuracy-tooltip" style={tooltipStyle}>
            <div className="chart-tooltip-title">
              Predicted {hover.label} xPts
            </div>
            <div className="chart-tooltip-row">
              <span>Players</span>
              <strong>{hover.n}</strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Mean predicted</span>
              <strong>{hover.meanXp.toFixed(2)}</strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Mean actual</span>
              <strong>{hover.meanActual.toFixed(2)}</strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Bias</span>
              <strong className={hover.meanActual - hover.meanXp >= 0 ? "good" : "bad"}>
                {signed(hover.meanActual - hover.meanXp, 2)}
              </strong>
            </div>
            <div className="chart-tooltip-foot">±1 SE = ±{hover.se.toFixed(2)} pts</div>
          </div>
        )}
      </div>
      <p className="chart-note">
        Players are grouped by predicted xPts (0–0.5, 0.5–1, … 8+). Each point is a group&apos;s
        mean prediction vs its mean actual points; vertical bars show ±1 standard error.
      </p>
    </div>
  );
}
