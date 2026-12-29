import React, { useEffect, useMemo, useRef, useState } from "react";

const DEFAULT_WIDTH = 960;
const HEIGHT = 320;
const BASE_PAD = { top: 28, right: 32, bottom: 44, left: 52 };

const SERIES = [
  { key: "actual", label: "Model actual", short: "actual", color: "#111827", dash: null },
  { key: "predicted", label: "Predicted", short: "predicted", color: "#2563eb", dash: null },
  { key: "average", label: "Average manager", short: "avg", color: "#9ca3af", dash: "5 5" },
  { key: "best", label: "Best possible XI", short: "best", color: "#0f7b4f", dash: null },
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
  const finished = useMemo(() => gameweeks.filter((gw) => gw.finished), [gameweeks]);
  const [hover, setHover] = useState(null);
  const [hidden, setHidden] = useState(() => new Set());
  const [width, setWidth] = useState(DEFAULT_WIDTH);
  const chartRef = useRef(null);
  const svgRef = useRef(null);

  const hasChart = finished.length > 0;

  useEffect(() => {
    const el = chartRef.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver((entries) => {
      const next = entries[0]?.contentRect?.width;
      if (next) setWidth(Math.max(320, Math.round(next)));
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [hasChart]);

  const toggleSeries = (key) => {
    setHidden((prev) => {
      const next = new Set(prev);
      if (next.has(key)) {
        next.delete(key);
      } else if (prev.size < SERIES.length - 1) {
        next.add(key);
      }
      return next;
    });
  };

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

  const visible = withCumulative.filter((s) => !hidden.has(s.key));
  const active = visible.length > 0 ? visible : withCumulative;

  const plotW = width - BASE_PAD.left - BASE_PAD.right;
  const plotH = HEIGHT - BASE_PAD.top - BASE_PAD.bottom;
  const maxValue = Math.max(1, ...active.flatMap((s) => s.cumulative));
  const step = niceStep(maxValue / 4);
  const maxY = Math.ceil(maxValue / step) * step;
  const yMax = maxY * 1.06; // small headroom so the top series never touches the top gridline
  const tickValues = [];
  for (let v = 0; v <= maxY + 1e-9; v += step) tickValues.push(v);

  const xInset = finished.length > 1 ? Math.min(28, plotW * 0.04) : 0;
  const xs = finished.map((_, index) =>
    finished.length === 1
      ? BASE_PAD.left + plotW / 2
      : BASE_PAD.left + xInset + (index * (plotW - xInset * 2)) / (finished.length - 1)
  );
  const y = (value) => BASE_PAD.top + plotH - (value / yMax) * plotH;

  // Thin out x-axis labels on narrow screens or long season runs so they never collide.
  const maxLabels = Math.max(3, Math.floor(plotW / 64));
  const labelEvery = Math.max(1, Math.ceil(finished.length / maxLabels));
  const labelIndices = new Set();
  for (let i = 0; i < finished.length; i += labelEvery) labelIndices.add(i);
  const lastIndex = finished.length - 1;
  if (!labelIndices.has(lastIndex)) {
    const previous = lastIndex - (lastIndex % labelEvery);
    if (lastIndex - previous < labelEvery) labelIndices.delete(previous);
    labelIndices.add(lastIndex);
  }

  const handleMove = (event) => {
    const svg = svgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const svgX = ((event.clientX - rect.left) / rect.width) * width;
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
  const hoverX = hoverState !== null ? xs[hoverState] : null;
  const bandWidth = finished.length > 1 ? xs[1] - xs[0] : 48;

  const actualSeries = active.find((s) => s.key === "actual");
  const areaPath =
    actualSeries && actualSeries.cumulative.length > 1
      ? `M ${xs[0]} ${y(actualSeries.cumulative[0])} ${actualSeries.cumulative
          .map((value, index) => `L ${xs[index]} ${y(value)}`)
          .join(" ")} L ${xs[xs.length - 1]} ${y(0)} L ${xs[0]} ${y(0)} Z`
      : null;

  const tooltipShift =
    hoverX === null
      ? "translateX(-50%)"
      : hoverX < 240
        ? "translateX(0)"
        : hoverX > width - 240
          ? "translateX(-100%)"
          : "translateX(-50%)";

  return (
    <div ref={chartRef}>
      <div className="legend">
        {withCumulative.map((s) => {
          const isHidden = hidden.has(s.key);
          return (
            <button
              key={s.key}
              type="button"
              className={`legend-item ${isHidden ? "is-hidden" : ""}`}
              onClick={() => toggleSeries(s.key)}
              aria-pressed={!isHidden}
              title={isHidden ? `Show ${s.label}` : `Hide ${s.label}`}
            >
              <i
                className={`legend-swatch ${s.dash ? "dashed" : ""}`}
                style={{ borderColor: s.color }}
              />
              {s.label}
              <strong>{s.cumulative[s.cumulative.length - 1].toFixed(0)}</strong>
            </button>
          );
        })}
      </div>

      <div className="chart" onMouseLeave={() => setHover(null)}>
        <svg
          ref={svgRef}
          viewBox={`0 0 ${width} ${HEIGHT}`}
          role="img"
          aria-label="Cumulative points chart"
          onMouseMove={handleMove}
        >
          <defs>
            <linearGradient id="cumulative-area" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#111827" stopOpacity="0.10" />
              <stop offset="100%" stopColor="#111827" stopOpacity="0" />
            </linearGradient>
          </defs>

          {tickValues.map((value) => (
            <g key={value}>
              <line
                x1={BASE_PAD.left}
                x2={width - BASE_PAD.right}
                y1={y(value)}
                y2={y(value)}
                stroke="#f0f0ee"
                strokeWidth="1"
              />
              <text
                x={BASE_PAD.left - 12}
                y={y(value) + 4}
                textAnchor="end"
                fontSize="12"
                fill="#8a8a8a"
              >
                {value}
              </text>
            </g>
          ))}

          <line
            x1={BASE_PAD.left}
            x2={width - BASE_PAD.right}
            y1={BASE_PAD.top + plotH}
            y2={BASE_PAD.top + plotH}
            stroke="#d9d9d6"
            strokeWidth="1"
          />

          {finished.map((gw, index) =>
            labelIndices.has(index) ? (
              <text
                key={gw.gameweek}
                x={xs[index]}
                y={HEIGHT - 14}
                textAnchor="middle"
                fontSize="12"
                fill={hoverState === index ? "#1f1f1f" : "#8a8a8a"}
                fontWeight={hoverState === index ? 600 : 400}
              >
                GW{gw.gameweek}
              </text>
            ) : null
          )}

          {hoverState !== null && (
            <>
              <rect
                x={xs[hoverState] - bandWidth / 2}
                y={BASE_PAD.top}
                width={bandWidth}
                height={plotH}
                fill="rgba(17, 24, 39, 0.04)"
              />
              <line
                x1={xs[hoverState]}
                x2={xs[hoverState]}
                y1={BASE_PAD.top}
                y2={BASE_PAD.top + plotH}
                stroke="#c9c9c5"
                strokeWidth="1"
                strokeDasharray="3 3"
              />
            </>
          )}

          {areaPath && <path d={areaPath} fill="url(#cumulative-area)" />}

          {active.map((s) => (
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
            style={{ left: `${(hoverX / width) * 100}%`, transform: tooltipShift }}
          >
            <div className="chart-tooltip-title">Gameweek {hoveredGw.gameweek}</div>
            {active.map((s) => (
              <div className="chart-tooltip-row" key={s.key}>
                <i className="legend-swatch" style={{ borderColor: s.color }} />
                <span>{s.label}</span>
                <strong>{s.cumulative[hoverState].toFixed(1)}</strong>
              </div>
            ))}
            <div className="chart-tooltip-foot">
              This GW: actual {hoveredGw.actual_points} \ predicted{" "}
              {hoveredGw.predicted_points.toFixed(1)} \ avg {hoveredGw.average_score} \ best{" "}
              {hoveredGw.best_xi_points !== null ? hoveredGw.best_xi_points.toFixed(0) : "—"}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
