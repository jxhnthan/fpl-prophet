import React, { useMemo, useRef, useState } from "react";

const WIDTH = 960;
const HEIGHT = 290;
const PAD = { top: 20, right: 28, bottom: 38, left: 52 };

const SERIES = [
  { key: "actual", label: "Model actual", color: "#111827", dash: null },
  { key: "predicted", label: "Predicted", color: "#2563eb", dash: null },
  { key: "average", label: "Average manager", color: "#9ca3af", dash: "5 5" },
  { key: "best", label: "Best possible XI", color: "#0f7b4f", dash: null },
];

function cumulative(values) {
  let running = 0;
  return values.map((value) => (running += Number(value)));
}

function niceStep(raw) {
  if (raw <= 0) return 1;
  const power = 10 ** Math.floor(Math.log10(raw));
  const fraction = raw / power;
  const nice = fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 5 ? 5 : 10;
  return nice * power;
}

export default function CumulativeChart({ gameweeks }) {
  const finished = gameweeks.filter((gw) => gw.finished);
  const [hover, setHover] = useState(null);
  const svgRef = useRef(null);

  const withCumulative = useMemo(
    () =>
      SERIES.map((s) => ({
        ...s,
        values: finished.map((gw) => ({
          actual: gw.actual_points,
          predicted: gw.predicted_points,
          average: gw.average_score,
          best: gw.best_xi_points ?? 0,
        })[s.key]),
      })).map((s) => ({ ...s, cumulative: cumulative(s.values) })),
    [finished]
  );

  if (finished.length === 0) {
    return (
      <div className="chart-empty">
        No finished gameweeks yet. The optimiser records a squad automatically each gameweek;
        results appear here once the gameweek finishes.
      </div>
    );
  }

  const plotW = WIDTH - PAD.left - PAD.right;
  const plotH = HEIGHT - PAD.top - PAD.bottom;
  const maxValue = Math.max(1, ...withCumulative.flatMap((s) => s.cumulative));
  const step = niceStep(maxValue / 4);
  const maxY = Math.ceil(maxValue / step) * step;
  const tickValues = [];
  for (let v = 0; v <= maxY + 1e-9; v += step) tickValues.push(v);

  const xs = finished.map((_, index) =>
    finished.length === 1
      ? PAD.left + plotW / 2
      : PAD.left + (index * plotW) / (finished.length - 1)
  );
  const y = (value) => PAD.top + plotH - (value / maxY) * plotH;

  const handleMove = (event) => {
    const svg = svgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const svgX = ((event.clientX - rect.left) / rect.width) * WIDTH;
    let best = 0;
    let bestDistance = Infinity;
    xs.forEach((px, index) => {
      const distance = Math.abs(px - svgX);
      if (distance < bestDistance) {
        bestDistance = distance;
        best = index;
      }
    });
    setHover(best);
  };

  let hoverState = hover;
  if (hoverState !== null && hoverState >= finished.length) hoverState = null;
  const hoveredGw = hoverState !== null ? finished[hoverState] : null;
  const hoverPct = hoverState !== null ? (xs[hoverState] / WIDTH) * 100 : 0;

  return (
    <div>
      <div className="legend">
        {withCumulative.map((s) => (
          <span key={s.key} className="legend-item">
            <i
              className={`legend-swatch ${s.dash ? "dashed" : ""}`}
              style={{ borderColor: s.color }}
            />
            {s.label}
            <strong>{s.cumulative[s.cumulative.length - 1].toFixed(0)}</strong>
          </span>
        ))}
      </div>

      <div
        className="chart"
        onMouseLeave={() => setHover(null)}
      >
        <svg
          ref={svgRef}
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-label="Cumulative points chart"
          onMouseMove={handleMove}
        >
          {tickValues.map((value) => (
            <g key={value}>
              <line
                x1={PAD.left}
                x2={WIDTH - PAD.right}
                y1={y(value)}
                y2={y(value)}
                stroke="#ececeb"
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

          <line
            x1={PAD.left}
            x2={WIDTH - PAD.right}
            y1={PAD.top + plotH}
            y2={PAD.top + plotH}
            stroke="#d9d9d6"
            strokeWidth="1"
          />

          {finished.map((gw, index) => (
            <text
              key={gw.gameweek}
              x={xs[index]}
              y={HEIGHT - 10}
              textAnchor="middle"
              fontSize="11.5"
              fill={hoverState === index ? "#1f1f1f" : "#8a8a8a"}
              fontWeight={hoverState === index ? 600 : 400}
            >
              GW{gw.gameweek}
            </text>
          ))}

          {hoverState !== null && (
            <line
              x1={xs[hoverState]}
              x2={xs[hoverState]}
              y1={PAD.top}
              y2={PAD.top + plotH}
              stroke="#bdbdb9"
              strokeWidth="1"
              strokeDasharray="3 3"
            />
          )}

          {withCumulative.map((s) => (
            <g key={s.key}>
              {s.cumulative.length > 1 && (
                <polyline
                  fill="none"
                  stroke={s.color}
                  strokeWidth="2"
                  strokeDasharray={s.dash || undefined}
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  points={s.cumulative
                    .map((value, index) => `${xs[index]},${y(value)}`)
                    .join(" ")}
                  vectorEffect="non-scaling-stroke"
                />
              )}
              {s.cumulative.map((value, index) => (
                <circle
                  key={finished[index].gameweek}
                  cx={xs[index]}
                  cy={y(value)}
                  r={hoverState === index ? 5.5 : 4}
                  fill={s.color}
                  stroke="#ffffff"
                  strokeWidth="2"
                >
                  <title>{`${s.label} GW${finished[index].gameweek}: ${value.toFixed(1)}`}</title>
                </circle>
              ))}
            </g>
          ))}
        </svg>

        {hoveredGw && (
          <div
            className="chart-tooltip"
            style={{
              left: `${hoverPct}%`,
              transform:
                hoverPct < 18
                  ? "translateX(0)"
                  : hoverPct > 82
                    ? "translateX(-100%)"
                    : "translateX(-50%)",
            }}
          >
            <div className="chart-tooltip-title">Gameweek {hoveredGw.gameweek}</div>
            {withCumulative.map((s) => (
              <div className="chart-tooltip-row" key={s.key}>
                <i className="legend-swatch" style={{ borderColor: s.color }} />
                <span>{s.label}</span>
                <strong>{s.cumulative[hoverState].toFixed(1)}</strong>
              </div>
            ))}
            <div className="chart-tooltip-foot">
              Cumulative · GW points: actual {hoveredGw.actual_points} · predicted{" "}
              {hoveredGw.predicted_points.toFixed(1)} · avg {hoveredGw.average_score} · best{" "}
              {hoveredGw.best_xi_points !== null ? hoveredGw.best_xi_points.toFixed(0) : "—"}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
