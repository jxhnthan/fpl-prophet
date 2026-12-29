import React from "react";
import TeamBadge from "./TeamBadge.jsx";

export default function PlayerChip({
  player,
  showActual,
  isCaptain = false,
  isVice = false,
  isRiskPick = false,
  subIn = false,
  subOut = false,
  compact = false,
  order = null,
}) {
  const expected = Number(player.expected_points);
  const actual = Number(player.actual_points);
  const yetToPlay = Boolean(player.yet_to_play);
  const tone = !showActual
    ? "pending"
    : actual > expected
      ? "good"
      : actual < expected
        ? "bad"
        : "neutral";

  const classes = [
    "chip",
    compact ? "compact" : "",
    subOut ? "subbed-out" : "",
    isRiskPick ? "risk-pick" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={classes}>
      {isRiskPick && <span className="risk-tag">Punt</span>}
      {order !== null && <span className="chip-order">{order}</span>}
      <div className="chip-shirt">
        <TeamBadge code={player.team_code} team={player.team} size={compact ? 34 : 40} />
        {isCaptain && <span className="cap-badge captain">C</span>}
        {isVice && <span className="cap-badge vice">V</span>}
        {subIn && <span className="cap-badge sub">IN</span>}
        {subOut && <span className="cap-badge out">OUT</span>}
      </div>
      <div className="chip-name" title={player.name}>
        {player.name}
      </div>
      <div className="chip-meta">
        {player.team} \ {player.opponent}
      </div>
      <div className="chip-stats">
        <span className="xp" title="Projected points">
          <span className="stat-label">xPts</span>
          {expected.toFixed(1)}
        </span>
        {showActual &&
          (yetToPlay ? (
            <span className="pts pending yet-to-play" title="Match has not been played yet">
              Yet to play
            </span>
          ) : (
            <span className={`pts ${tone}`} title="Actual points">
              <span className="stat-label">Pts</span>
              {actual}
            </span>
          ))}
      </div>
    </div>
  );
}
