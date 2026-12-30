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

export const POSITION_COLORS = {
  GKP: "#b45309",
  DEF: "#2563eb",
  MID: "#0f7b4f",
  FWD: "#c96442",
};

export const niceStep = (raw) => {
  if (raw <= 0) return 1;
  const power = 10 ** Math.floor(Math.log10(raw));
  const fraction = raw / power;
  const nice = fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 5 ? 5 : 10;
  return nice * power;
};

export const formationFromPlayers = (players = []) => {
  const counts = { DEF: 0, MID: 0, FWD: 0 };
  for (const player of players) {
    if (player.position in counts) counts[player.position] += 1;
  }
  return `${counts.DEF}-${counts.MID}-${counts.FWD}`;
};
