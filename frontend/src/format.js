export const money = (tenths) => `£${(Number(tenths) / 10).toFixed(1)}m`;

export const signed = (value, digits = 0) => {
  if (value === null || value === undefined) return "—";
  const num = Number(value);
  return `${num > 0 ? "+" : ""}${num.toFixed(digits)}`;
};

export const percent = (value, digits = 1) =>
  value === null || value === undefined ? "—" : `${signed(value, digits)}%`;

export const deltaClass = (value) => {
  if (value === null || value === undefined || Number(value) === 0) return "neutral";
  return Number(value) > 0 ? "good" : "bad";
};

export const POSITIONS = ["GKP", "DEF", "MID", "FWD"];

export const formationFromPlayers = (players = []) => {
  const counts = { DEF: 0, MID: 0, FWD: 0 };
  for (const player of players) {
    if (player.position in counts) counts[player.position] += 1;
  }
  return `${counts.DEF}-${counts.MID}-${counts.FWD}`;
};
