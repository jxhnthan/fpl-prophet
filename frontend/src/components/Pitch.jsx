import React from "react";
import PlayerChip from "./PlayerChip.jsx";
import { formationFromPlayers, POSITIONS } from "../format.js";

function PitchMarkings() {
  return (
    <svg
      className="pitch-markings"
      viewBox="0 0 100 140"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <rect x="2" y="2" width="96" height="136" fill="none" stroke="currentColor" strokeWidth="0.5" />
      <line x1="2" y1="70" x2="98" y2="70" stroke="currentColor" strokeWidth="0.5" />
      <circle cx="50" cy="70" r="11" fill="none" stroke="currentColor" strokeWidth="0.5" />
      <rect x="28" y="2" width="44" height="16" fill="none" stroke="currentColor" strokeWidth="0.5" />
      <rect x="38" y="2" width="24" height="7" fill="none" stroke="currentColor" strokeWidth="0.5" />
      <rect x="28" y="122" width="44" height="16" fill="none" stroke="currentColor" strokeWidth="0.5" />
      <rect x="38" y="131" width="24" height="7" fill="none" stroke="currentColor" strokeWidth="0.5" />
    </svg>
  );
}

export default function Pitch({
  detail,
  captainName,
  viceName,
  subIn,
  subOut,
  riskIds = new Set(),
}) {
  const showActual = detail.finished || detail.live;
  const rows = POSITIONS.map((position) => ({
    position,
    players: detail.starting.filter((player) => player.position === position),
  })).filter((row) => row.players.length > 0);

  const formation = detail.formation || formationFromPlayers(detail.starting);

  return (
    <div className="pitch-wrap">
      <div className="pitch">
        <PitchMarkings />
        <div className="pitch-head">
          <span className="pitch-pill formation-pill" title="Formation">
            <span className="pitch-pill-label">Formation</span>
            <strong>{formation}</strong>
          </span>
          <span className="pitch-total">
            <span className="pitch-pill" title="Projected points">
              <span className="pitch-pill-label">Projected</span>
              <strong>{detail.predicted_points.toFixed(1)}</strong>
            </span>
            {showActual && (
              <span
                className={`pitch-pill actual ${
                  detail.actual_points >= detail.predicted_points ? "good" : "bad"
                }`}
                title="Actual points"
              >
                <span className="pitch-pill-label">Actual</span>
                <strong>{detail.actual_points}</strong>
              </span>
            )}
          </span>
        </div>
        <div className="pitch-rows">
          {rows.map((row) => (
            <div className="pitch-row" key={row.position}>
              {row.players.map((player) => (
                <PlayerChip
                  key={player.id}
                  player={player}
                  showActual={showActual}
                  isCaptain={player.role === "captain" && player.name === captainName}
                  isVice={player.role === "vice_captain" && player.name === viceName}
                  isRiskPick={riskIds.has(player.id)}
                  subIn={subIn.has(player.id)}
                  subOut={subOut.has(player.id)}
                />
              ))}
            </div>
          ))}
        </div>
      </div>

      <div className="bench">
        <div className="bench-title">Bench</div>
        <div className="bench-row">
          {detail.bench.map((player, index) => (
            <PlayerChip
              key={player.id}
              player={player}
              showActual={showActual}
              subIn={subIn.has(player.id)}
              compact
              order={index + 1}
            />
          ))}
        </div>
      </div>
    </div>
  );
}
