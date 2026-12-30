import React, { useState } from "react";
import Pitch from "./Pitch.jsx";
import TeamBadge from "./TeamBadge.jsx";
import { deltaClass, money, percent, signed } from "../format.js";
import { useMediaQuery } from "../useMediaQuery.js";

function PlayerTable({ players }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Pos</th>
            <th>Player</th>
            <th className="col-mobile-hide">Team</th>
            <th>Fixture</th>
            <th className="num">xPts</th>
            <th className="num col-mobile-hide">Ceiling</th>
            <th className="num col-mobile-hide">Mins</th>
            <th className="num">Actual</th>
          </tr>
        </thead>
        <tbody>
          {players.map((p) => (
            <tr key={p.id}>
              <td>
                <span className="pos">{p.position}</span>
              </td>
              <td>
                <strong>{p.name}</strong>
                {p.role === "captain" && <span className="badge c">C</span>}
                {p.role === "vice_captain" && <span className="badge v">V</span>}
              </td>
              <td className="col-mobile-hide">
                <span className="team-cell">
                  <TeamBadge code={p.team_code} team={p.team} size={16} />
                  {p.team}
                </span>
              </td>
              <td>{p.opponent}</td>
              <td className="num">{Number(p.expected_points).toFixed(2)}</td>
              <td className="num col-mobile-hide">{Number(p.ceiling).toFixed(1)}</td>
              <td className="num col-mobile-hide">{p.minutes}'</td>
              <td
                className={`num ${
                  p.yet_to_play
                    ? "neutral"
                    : p.actual_points >= p.expected_points
                      ? "good"
                      : "bad"
                }`}
              >
                {p.yet_to_play ? <span className="yet-to-play-label">Yet to play</span> : p.actual_points}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function BestXITable({ players, points, delta, pctValue }) {
  if (!players || players.length === 0) return null;
  return (
    <div className="best-xi">
      <div className="best-xi-head">
        <h3>Best possible XI (hindsight)</h3>
        <span className="muted">
          {points.toFixed(0)} pts \ model {signed(delta, 1)} ({percent(pctValue)})
        </span>
      </div>
      <div className="best-xi-list">
        {players.map((p) => (
          <div className="best-xi-item" key={p.id}>
            <span className="pos">{p.position}</span>
            <TeamBadge code={p.team_code} team={p.team} size={16} />
            <span className="best-xi-name">
              {p.name}
              {p.is_captain && <span className="badge c">C</span>}
            </span>
            <span className="best-xi-team">{p.team}</span>
            <strong className="best-xi-pts">{p.points}</strong>
          </div>
        ))}
      </div>
    </div>
  );
}

function RiskBox({ detail, punts }) {
  const risk = Number(detail.risk || 0);
  const pct = Math.round(risk * 100);
  const neutral = risk <= 0;
  const expected = Number(detail.predicted_points || 0);
  const adjusted = Number(detail.objective_points ?? expected);
  const uplift = adjusted - expected;
  const fill = Math.max(0, Math.min(100, pct));

  return (
    <aside className={neutral ? "risk-box neutral" : "risk-box"} aria-label="Risk appetite">
      <div className="risk-grid">
        <div className="risk-tile risk-tile-exposure">
          <div className="risk-tile-head">
            <span className="risk-eyebrow">Risk appetite</span>
            <span className="risk-caption">
              {neutral
                ? "pure expected points"
                : `${punts.length} punt pick${punts.length === 1 ? "" : "s"}`}
            </span>
          </div>
          <strong className="risk-value">{pct}%</strong>
          <div
            className="risk-meter"
            role="meter"
            aria-label="Risk appetite"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={pct}
          >
            <span className="risk-meter-fill" style={{ width: `${fill}%` }} />
            <span className="risk-meter-thumb" style={{ left: `${fill}%` }} />
          </div>
          <div className="risk-meter-scale" aria-hidden="true">
            <span>0%</span>
            <span>50%</span>
            <span>100%</span>
          </div>
        </div>

        <div className="risk-tile risk-tile-stat">
          <span className="risk-stat-label">Expected</span>
          <span className="risk-stat-value">
            {expected.toFixed(1)}
            <span className="risk-stat-unit">pts</span>
          </span>
        </div>

        {!neutral && (
          <div className="risk-tile risk-tile-stat accent">
            <span className="risk-stat-label">Risk-adjusted</span>
            <span className="risk-stat-value">
              {adjusted.toFixed(1)}
              <span className="risk-stat-unit">pts</span>
            </span>
            <span className="risk-stat-delta">+{uplift.toFixed(1)} vs expected</span>
          </div>
        )}

        <div
          className={`risk-tile risk-tile-explainer${
            !neutral && punts.length === 0 ? " wide" : ""
          }`}
        >
          <span className="risk-tile-title">How scoring works</span>
          {neutral ? (
            <p className="risk-box-note">
              The squad maximises projected points without chasing historical ceilings.
            </p>
          ) : (
            <>
              <div className="risk-formula">
                <span>Expected</span>
                <span className="risk-formula-op">+</span>
                <strong>{pct}%</strong>
                <span className="risk-formula-op">×</span>
                <span>(Ceiling − Expected)</span>
              </div>
              <dl className="risk-notes">
                <div>
                  <dt>Ceiling</dt>
                  <dd>Player&apos;s 90th percentile gameweek score</dd>
                </div>
                <div>
                  <dt>Punt picks</dt>
                  <dd>Biggest upside at a small expected-points cost</dd>
                </div>
                <div>
                  <dt>Captain</dt>
                  <dd>Stays on the highest expected-points starter</dd>
                </div>
              </dl>
            </>
          )}
        </div>

        {!neutral && punts.length > 0 && (
          <div className="risk-tile risk-tile-picks">
            <span className="risk-tile-title">Punt picks</span>
            <div className="risk-picks">
              <div className="risk-pick-row risk-pick-head">
                <span />
                <span>Player</span>
                <span className="risk-metric">xPts</span>
                <span className="risk-metric">Ceiling</span>
                <span className="risk-metric">Uplift</span>
              </div>
              {punts.map((p) => (
                <div className="risk-pick-row" key={p.id}>
                  <span className="pos">{p.position}</span>
                  <span className="risk-pick-player">
                    <strong>{p.name}</strong>
                    <span className="risk-pick-team">{p.team}</span>
                  </span>
                  <span className="risk-metric">{Number(p.expected_points).toFixed(1)}</span>
                  <span className="risk-metric">{Number(p.ceiling).toFixed(0)}</span>
                  <span className="risk-metric strong">
                    +{Number(p.risk_uplift).toFixed(1)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}

export default function GameweekDetail({ detail, onClose }) {
  const [view, setView] = useState("pitch");
  const isMobile = useMediaQuery("(max-width: 720px)");
  const effectiveView = isMobile ? "table" : view;
  const hasResult = detail.finished || detail.live;
  const risk = Number(detail.risk || 0);
  const subs = detail.substitutions || [];
  const subIn = new Set(subs.map(([, inId]) => inId));
  const subOut = new Set(subs.map(([outId]) => outId));
  const names = new Map([...detail.starting, ...detail.bench].map((p) => [p.id, p.name]));

  const punts =
    risk > 0
      ? detail.starting
          .filter((p) => p.role !== "captain" && Number(p.risk_uplift || 0) > 0)
          .sort((a, b) => Number(b.risk_uplift) - Number(a.risk_uplift))
          .slice(0, 3)
      : [];
  const riskIds = new Set(punts.map((p) => p.id));
  const yetToPlayCount = detail.starting.filter((p) => p.yet_to_play).length;

  const notes = [];
  if (detail.retrospective) {
    notes.push(
      "This snapshot was taken after the gameweek deadline, so the projection used stats from the gameweek itself (hindsight)."
    );
  }
  if (detail.effective_captain_id !== detail.captain_id) {
    notes.push(
      `Captain ${detail.captain_name} did not play — ${detail.effective_captain_name} received the armband.`
    );
  }
  if (subs.length) {
    notes.push(
      "Automatic substitutions: " +
        subs
          .map(([outId, inId]) => `${names.get(outId) || outId} → ${names.get(inId) || inId}`)
          .join(", ")
    );
  }
  if (detail.actual_points !== detail.actual_raw_points) {
    notes.push(`Raw starting-XI score before autosubs: ${detail.actual_raw_points}.`);
  }

  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>
            GW{detail.gameweek} \ {detail.formation} \ {money(detail.cost)}
          </h2>
          <p className="muted">Snapshot taken {new Date(detail.created_at).toLocaleString()}</p>
        </div>
        <div className="panel-actions">
          {!isMobile && (
            <div className="segmented">
              <button
                type="button"
                className={view === "pitch" ? "active" : ""}
                onClick={() => setView("pitch")}
              >
                Pitch
              </button>
              <button
                type="button"
                className={view === "table" ? "active" : ""}
                onClick={() => setView("table")}
              >
                Table
              </button>
            </div>
          )}
          <button type="button" className="btn ghost small" onClick={onClose}>
            Close
          </button>
        </div>
      </div>

      <div className="detail-summary">
        <div>
          <span className="k">Predicted</span>
          <span className="v">{detail.predicted_points.toFixed(1)}</span>
        </div>
        <div>
          <span className="k">
            Actual{detail.finished ? "" : detail.live ? " (live)" : " (pending)"}
          </span>
          <span className={`v ${hasResult ? deltaClass(detail.delta_predicted) : "neutral"}`}>
            {hasResult ? detail.actual_points : "—"}
          </span>
          {yetToPlayCount > 0 && (
            <span className="detail-note">{yetToPlayCount} yet to play</span>
          )}
        </div>
        <div>
          <span className="k">vs Predicted</span>
          <span className={`v ${hasResult ? deltaClass(detail.delta_predicted) : "neutral"}`}>
            {hasResult
              ? `${signed(detail.delta_predicted, 1)} (${percent(detail.pct_predicted)})`
              : "—"}
          </span>
        </div>
        <div>
          <span className="k">Average</span>
          <span className="v">{detail.finished ? detail.average_score : "—"}</span>
        </div>
        <div>
          <span className="k">vs Average</span>
          <span className={`v ${detail.finished ? deltaClass(detail.delta_average) : "neutral"}`}>
            {detail.finished
              ? `${signed(detail.delta_average)} (${percent(detail.pct_average)})`
              : "—"}
          </span>
        </div>
        <div>
          <span className="k">Best possible XI</span>
          <span className="v">{hasResult ? detail.best_xi_points.toFixed(0) : "—"}</span>
        </div>
        <div>
          <span className="k">vs Best</span>
          <span className={`v ${hasResult ? deltaClass(detail.delta_best) : "neutral"}`}>
            {hasResult ? `${signed(detail.delta_best, 1)} (${percent(detail.pct_best)})` : "—"}
          </span>
        </div>
        <div>
          <span className="k">Captain</span>
          <span className="v">
            {detail.captain_name} ({detail.captain_points})
          </span>
        </div>
        <div>
          <span className="k">Risk appetite</span>
          <span className="v">{Math.round(risk * 100)}%</span>
        </div>
        {detail.diagnostics && (
          <>
            <div>
              <span className="k">Player MAE</span>
              <span className="v">{detail.diagnostics.mae.toFixed(2)}</span>
            </div>
            <div>
              <span className="k">Rank corr.</span>
              <span className="v">{detail.diagnostics.spearman.toFixed(2)}</span>
            </div>
            <div>
              <span className="k">Top-20 avg pts</span>
              <span className="v">{detail.diagnostics.top20_actual.toFixed(1)}</span>
            </div>
          </>
        )}
      </div>

      <RiskBox detail={detail} punts={punts} />

      {effectiveView === "pitch" ? (
        <Pitch
          detail={detail}
          captainName={detail.captain_name}
          viceName={detail.vice_captain_name}
          subIn={subIn}
          subOut={subOut}
          riskIds={riskIds}
        />
      ) : (
        <>
          <h3>Starting XI</h3>
          <PlayerTable players={detail.starting} />
          <h3>Bench</h3>
          <PlayerTable players={detail.bench} />
        </>
      )}

      <BestXITable
        players={detail.best_xi}
        points={detail.best_xi_points ?? 0}
        delta={detail.delta_best ?? 0}
        pctValue={detail.pct_best}
      />

      {notes.length > 0 && (
        <div className="notes">
          {notes.map((note) => (
            <p key={note}>{note}</p>
          ))}
        </div>
      )}
    </section>
  );
}
