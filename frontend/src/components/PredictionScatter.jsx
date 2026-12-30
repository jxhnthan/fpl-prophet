import React, { useMemo, useRef, useState } from "react";
import { POSITION_COLORS, POSITIONS, niceStep, signed } from "../format.js";
import { useElementWidth } from "../useElementWidth.js";

const HEIGHT = 360;
const PAD = { top: 22, right: 24, bottom: 46, left: 48 };
const FALLBACK_COLOR = "#9ca3af";

function buildBins(samples) {
  const bins = new Map();
  for (const sample of samples) {
    const xp = Number(sample.xp);
    const actual = Number(sample.actual);
    if (!Number.isFinite(xp) || !Number.isFinite(actual)) continue;
    const position = POSITIONS.includes(sample.position) ? sample.position : "OTHER";
    const key = `${position}|${Math.round(xp * 10)}|${actual}`;
    let bin = bins.get(key);
    if (!bin) {
      bin = { position, xpSum: 0, count: 0, actual, names: [] };
      bins.set(key, bin);
    }
    bin.xpSum += xp;
    bin.count += 1;
    if (bin.names.length < 3 && sample.name && !bin.names.includes(sample.name)) {
      bin.names.push(sample.name);
    }
  }
  return [...bins.values()].map((bin) => ({ ...bin, xp: bin.xpSum / bin.count }));
}

export default function PredictionScatter({ samples }) {
  const [containerRef, width] = useElementWidth(960);
  const svgRef = useRef(null);
  const [hidden, setHidden] = useState(() => new Set());
  const [hover, setHover] = useState(null);

  const allBins = useMemo(() => buildBins(samples), [samples]);
  const bins = useMemo(
    () => allBins.filter((bin) => !hidden.has(bin.position)),
    [allBins, hidden]
  );

  const positionCounts = useMemo(() => {
    const counts = {};
    for (const bin of allBins) counts[bin.position] = (counts[bin.position] || 0) + bin.count;
    return counts;
  }, [allBins]);

  const positions = Object.keys(positionCounts).sort(
    (a, b) => POSITIONS.indexOf(a) - POSITIONS.indexOf(b)
  );

  if (samples.length === 0) {
    return <div className="chart-empty">No player-level samples yet.</div>;
  }

  const maxX = Math.max(1, ...bins.map((bin) => bin.xp));
  const maxY = Math.max(1, ...bins.map((bin) => bin.actual));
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

  const ordered = [...bins].sort((a, b) => b.count - a.count);
  const radius = (count) => Math.min(14, 2.6 + Math.sqrt(count) * 1.25);

  const toggle = (position) => {
    setHover(null);
    setHidden((prev) => {
      const next = new Set(prev);
      if (next.has(position)) {
        next.delete(position);
      } else if (positions.length - next.size > 1) {
        next.add(position);
      }
      return next;
    });
  };

  const handleMove = (event) => {
    const svg = svgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const px = ((event.clientX - rect.left) / rect.width) * width;
    const py = ((event.clientY - rect.top) / rect.height) * HEIGHT;
    let best = null;
    let bestDistance = Infinity;
    for (const bin of ordered) {
      const distance = Math.hypot(x(bin.xp) - px, y(bin.actual) - py) - radius(bin.count);
      if (distance < bestDistance) {
        bestDistance = distance;
        best = bin;
      }
    }
    setHover(bestDistance <= 12 ? best : null);
  };

  let tooltipStyle = null;
  if (hover) {
    const hoverX = x(hover.xp);
    const hoverY = y(hover.actual);
    const tx =
      hoverX < 180 ? "0px" : hoverX > width - 180 ? "-100%" : "-50%";
    const ty = hoverY < 150 ? "14px" : "calc(-100% - 14px)";
    tooltipStyle = {
      left: `${hoverX}px`,
      top: `${hoverY}px`,
      transform: `translate(${tx}, ${ty})`,
    };
  }

  return (
    <div ref={containerRef}>
      <div className="legend">
        {positions.map((position) => (
          <button
            key={position}
            type="button"
            className={`legend-item ${hidden.has(position) ? "is-hidden" : ""}`}
            onClick={() => toggle(position)}
            aria-pressed={!hidden.has(position)}
            title={hidden.has(position) ? `Show ${position}` : `Hide ${position}`}
          >
            <i
              className="legend-dot"
              style={{ background: POSITION_COLORS[position] || FALLBACK_COLOR }}
            />
            {position === "OTHER" ? "Unknown" : position}
            <strong>{positionCounts[position]}</strong>
          </button>
        ))}
      </div>

      <div className="chart" onMouseLeave={() => setHover(null)}>
        <svg
          ref={svgRef}
          viewBox={`0 0 ${width} ${HEIGHT}`}
          role="img"
          aria-label="Predicted versus actual points scatter plot"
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
            y = x
          </text>

          {ordered.map((bin) => {
            const active = hover === bin;
            const r = radius(bin.count);
            return (
              <circle
                key={`${bin.position}-${bin.xp.toFixed(3)}-${bin.actual}-${bin.count}`}
                cx={x(bin.xp)}
                cy={y(bin.actual)}
                r={active ? r + 1.5 : r}
                fill={POSITION_COLORS[bin.position] || FALLBACK_COLOR}
                fillOpacity={active ? 0.8 : 0.55}
                stroke={active ? "#1f1f1f" : "#ffffff"}
                strokeWidth={active ? 1.5 : 0.75}
              />
            );
          })}

          <text
            x={PAD.left + plotW / 2}
            y={HEIGHT - 6}
            textAnchor="middle"
            fontSize="11.5"
            fill="#8a8a8a"
          >
            Predicted xPts
          </text>
          <text
            x={14}
            y={PAD.top + plotH / 2}
            transform={`rotate(-90 14 ${PAD.top + plotH / 2})`}
            textAnchor="middle"
            fontSize="11.5"
            fill="#8a8a8a"
          >
            Actual points
          </text>
        </svg>

        {hover && (
          <div className="chart-tooltip accuracy-tooltip" style={tooltipStyle}>
            <div className="chart-tooltip-title">{hover.names.join(", ") || "Players"}</div>
            <div className="chart-tooltip-row">
              <span>Predicted xPts</span>
              <strong>{hover.xp.toFixed(2)}</strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Actual points</span>
              <strong>{hover.actual}</strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Residual</span>
              <strong className={hover.actual - hover.xp >= 0 ? "good" : "bad"}>
                {signed(hover.actual - hover.xp, 2)}
              </strong>
            </div>
            <div className="chart-tooltip-foot">
              {hover.count} player-gameweek{hover.count === 1 ? "" : "s"} \ {hover.position}
            </div>
          </div>
        )}
      </div>
      <p className="chart-note">
        Each dot groups player-gameweeks with the same position, predicted xPts (to 0.1) and actual
        points; larger dots mean more players. The dashed line is perfect prediction (actual =
        predicted).
      </p>
    </div>
  );
}
