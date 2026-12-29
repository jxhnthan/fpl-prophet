import React from "react";
import { deltaClass, percent, signed } from "../format.js";

export default function GameweekTable({ gameweeks, selected, onSelect, nextGameweek }) {
  const ordered = [...gameweeks].reverse();
  const liveGameweek = gameweeks.find((gw) => gw.is_current && !gw.finished);
  const nextHasSnapshot = gameweeks.some((gw) => gw.gameweek === nextGameweek);

  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Tracked gameweeks</h2>
        <span className="muted">
          {gameweeks.length} snapshot{gameweeks.length === 1 ? "" : "s"}
        </span>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>GW</th>
              <th className="num">Predicted</th>
              <th className="num">Actual</th>
              <th className="num">Average</th>
              <th className="num">vs Avg</th>
              <th className="num">Best XI</th>
              <th className="num">vs Best</th>
              <th>Formation</th>
              <th>Captain</th>
            </tr>
          </thead>
          <tbody>
            {ordered.length === 0 && (
              <tr>
                <td colSpan={9} className="muted empty-cell">
                  No snapshots yet. The optimiser records the squad for GW{nextGameweek}{" "}
                  automatically.
                </td>
              </tr>
            )}
            {ordered.map((gw) => {
              const hasResult = (gw.finished || gw.live) && gw.best_xi_points !== null;
              const status = gw.finished ? "" : gw.live ? "(live)" : "(upcoming)";
              return (
                <tr
                  key={gw.gameweek}
                  className={`clickable ${selected === gw.gameweek ? "selected" : ""}`}
                  onClick={() => onSelect(gw.gameweek)}
                >
                  <td>
                    <strong>GW{gw.gameweek}</strong> <span className="muted">{status}</span>
                    {gw.risk > 0 && (
                      <span className="muted"> \ risk {Math.round(gw.risk * 100)}%</span>
                    )}
                    {gw.retrospective && (
                      <span
                        className="badge retro"
                        title="Snapshot created after the deadline; includes hindsight"
                      >
                        post-hoc
                      </span>
                    )}
                  </td>
                  <td className="num">{gw.predicted_points.toFixed(1)}</td>
                  <td className={`num ${hasResult ? deltaClass(gw.delta_predicted) : "neutral"}`}>
                    {hasResult ? gw.actual_points : "—"}
                  </td>
                  <td className="num">{gw.finished ? gw.average_score : "—"}</td>
                  <td className={`num ${gw.finished ? deltaClass(gw.delta_average) : "neutral"}`}>
                    {gw.finished
                      ? `${signed(gw.delta_average)} (${percent(gw.pct_average)})`
                      : "—"}
                  </td>
                  <td className="num">
                    {hasResult ? gw.best_xi_points.toFixed(0) : "—"}
                  </td>
                  <td className={`num ${hasResult ? deltaClass(gw.delta_best) : "neutral"}`}>
                    {hasResult
                      ? `${signed(gw.delta_best, 1)} (${percent(gw.pct_best)})`
                      : "—"}
                  </td>
                  <td>{gw.formation}</td>
                  <td>{gw.captain_name}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {liveGameweek && !nextHasSnapshot && (
        <p className="table-note">
          The GW{nextGameweek} squad launches once GW{liveGameweek.gameweek} is over.
        </p>
      )}
    </section>
  );
}
