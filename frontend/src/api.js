export async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || `Request failed (${response.status})`);
  }
  return data;
}

export const fetchSummary = (refresh = false) =>
  api(`/api/summary${refresh ? "?refresh=1" : ""}`);
export const fetchGameweek = (gameweek, refresh = false) =>
  api(`/api/gameweek/${gameweek}${refresh ? "?refresh=1" : ""}`);
export const fetchPlayers = (top = 25) => api(`/api/players?top=${top}`);
export const fetchAccuracy = (refresh = false) =>
  api(`/api/accuracy${refresh ? "?refresh=1" : ""}`);
