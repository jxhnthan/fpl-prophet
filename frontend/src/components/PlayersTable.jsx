import React from "react";
import TeamBadge from "./TeamBadge.jsx";
import { money } from "../format.js";

export default function PlayersTable({ data }) {
  if (!data) return null;
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Top projected players</h2>
        <span className="muted">GW{data.gameweek}</span>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Pos</th>
              <th>Player</th>
              <th>Team</th>
              <th className="col-mobile-hide">Price</th>
              <th className="num col-mobile-hide">Owned</th>
              <th>Fixture</th>
              <th className="num col-mobile-hide">FDR</th>
              <th className="num">xPts</th>
            </tr>
          </thead>
          <tbody>
            {data.players.map((player) => (
              <tr key={player.id}>
                <td>
                  <span className="pos">{player.position}</span>
                </td>
                <td>
                  <strong>{player.name}</strong>
                </td>
                <td>
                  <span className="team-cell">
                    <TeamBadge code={player.team_code} team={player.team} size={16} />
                    {player.team}
                  </span>
                </td>
                <td className="col-mobile-hide">{money(player.cost)}</td>
                <td className="num col-mobile-hide">{Number(player.selected_by).toFixed(1)}%</td>
                <td>{player.opponent}</td>
                <td className="num col-mobile-hide">{player.difficulty.toFixed(1)}</td>
                <td className="num">{player.expected_points.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
