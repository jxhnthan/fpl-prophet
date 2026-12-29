import React, { useState } from "react";

const BADGE_URL = (code) =>
  `https://resources.premierleague.com/premierleague/badges/100/t${code}.png`;

export default function TeamBadge({ code, team, size = 40, className = "" }) {
  const [failed, setFailed] = useState(false);

  if (!code || failed) {
    return (
      <span
        className={`team-badge fallback ${className}`}
        style={{ width: size, height: size, fontSize: Math.max(8, size * 0.26) }}
        title={team}
      >
        {team}
      </span>
    );
  }

  return (
    <img
      className={`team-badge ${className}`}
      src={BADGE_URL(code)}
      alt={team}
      width={size}
      height={size}
      loading="lazy"
      onError={() => setFailed(true)}
    />
  );
}
