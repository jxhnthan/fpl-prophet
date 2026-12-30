import React, { useState } from "react";
import { signed } from "../format.js";

const LIMIT = 5;

function MissList({ items, emptyLabel }) {
  if (items.length === 0) {
    return <p className="muted">{emptyLabel}</p>;
  }
  return (
    <div className="miss-list">
      {items.map((sample) => {
        const delta = Number(sample.actual) - Number(sample.xp);
        return (
          <div className="miss-row" key={`${sample.gameweek}-${sample.id}`}>
            <span className="pos">{sample.position}</span>
            <span className="miss-player">
              <strong>{sample.name}</strong>
              <span>
                {sample.team} \ GW{sample.gameweek}
              </span>
            </span>
            <span className="miss-numbers">
              <span>
                {Number(sample.xp).toFixed(1)} → {sample.actual}
              </span>
              <strong className={delta >= 0 ? "good" : "bad"}>{signed(delta, 1)}</strong>
            </span>
          </div>
        );
      })}
    </div>
  );
}

export default function BiggestMisses({ samples, gameweeks }) {
  const finished = [...gameweeks].sort((a, b) => b.gameweek - a.gameweek);
  const [selected, setSelected] = useState("all");

  const filtered =
    selected === "all"
      ? samples
      : samples.filter((sample) => sample.gameweek === selected);

  const overPredicted = [...filtered]
    .filter((sample) => Number(sample.xp) - Number(sample.actual) > 0)
    .sort(
      (a, b) =>
        Number(b.xp) - Number(b.actual) - (Number(a.xp) - Number(a.actual))
    )
    .slice(0, LIMIT);

  const underPredicted = [...filtered]
    .filter((sample) => Number(sample.actual) - Number(sample.xp) > 0)
    .sort(
      (a, b) =>
        Number(b.actual) - Number(b.xp) - (Number(a.actual) - Number(a.xp))
    )
    .slice(0, LIMIT);

  return (
    <div>
      <div className="misses-controls">
        <label>
          Gameweek
          <select
            value={selected}
            onChange={(event) =>
              setSelected(event.target.value === "all" ? "all" : Number(event.target.value))
            }
          >
            <option value="all">All finished</option>
            {finished.map((gw) => (
              <option key={gw.gameweek} value={gw.gameweek}>
                GW{gw.gameweek}
                {gw.retrospective ? " (post-hoc)" : ""}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="misses-grid">
        <div className="misses-col">
          <h4>
            <span className="miss-dot over" />
            Over-predicted
          </h4>
          <MissList items={overPredicted} emptyLabel="No over-predictions in this range." />
        </div>
        <div className="misses-col">
          <h4>
            <span className="miss-dot under" />
            Under-predicted
          </h4>
          <MissList items={underPredicted} emptyLabel="No under-predictions in this range." />
        </div>
      </div>
    </div>
  );
}
