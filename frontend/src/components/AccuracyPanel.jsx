import React from "react";
import AccuracyTrends from "./AccuracyTrends.jsx";
import BiggestMisses from "./BiggestMisses.jsx";
import CalibrationChart from "./CalibrationChart.jsx";
import PredictionScatter from "./PredictionScatter.jsx";
import ResidualsChart from "./ResidualsChart.jsx";
import { signed } from "../format.js";

const fmt = (value, digits = 2) =>
  value === null || value === undefined ? "—" : Number(value).toFixed(digits);

export default function AccuracyPanel({ data }) {
  const gameweeks = data?.gameweeks || [];
  const samples = data?.samples || [];

  if (gameweeks.length === 0 || samples.length === 0) {
    return (
      <section className="panel">
        <div className="panel-head">
          <h2>Model accuracy</h2>
        </div>
        <div className="chart-empty">
          Accuracy charts appear once a tracked gameweek finishes. The optimiser records one
          snapshot per gameweek; live gameweeks are scored when FPL marks them finished.
        </div>
      </section>
    );
  }

  const retrospective = gameweeks
    .filter((gw) => gw.retrospective)
    .map((gw) => `GW${gw.gameweek}`);
  const latest = gameweeks[gameweeks.length - 1];
  const overallBias =
    samples.reduce(
      (sum, sample) => sum + (Number(sample.actual) - Number(sample.xp)),
      0
    ) / samples.length;

  return (
    <div className="accuracy-panel">
      {retrospective.length > 0 && (
        <p className="accuracy-flag">
          <strong>{retrospective.join(", ")}</strong>{" "}
          {retrospective.length === 1 ? "was" : "were"} recorded after the deadline (post-hoc), so
          the projection had hindsight.
        </p>
      )}

      <section className="panel">
        <div className="panel-head">
          <h2>Predicted vs actual</h2>
          <span className="muted">
            {gameweeks.length} finished GW{gameweeks.length === 1 ? "" : "s"} \ {samples.length}{" "}
            player-gameweeks
          </span>
        </div>
        <PredictionScatter samples={samples} />
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>Calibration</h2>
          <span className="muted">Mean bias {signed(overallBias, 2)} pts</span>
        </div>
        <CalibrationChart samples={samples} />
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>Accuracy by gameweek</h2>
          <span className="muted">
            Latest GW{latest.gameweek}: MAE {fmt(latest.mae)} \ ρ {fmt(latest.spearman)}
          </span>
        </div>
        <AccuracyTrends gameweeks={gameweeks} />
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>Residuals</h2>
          <span className="muted">Actual − predicted</span>
        </div>
        <ResidualsChart samples={samples} />
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>Biggest misses</h2>
          <span className="muted">Largest prediction errors</span>
        </div>
        <BiggestMisses samples={samples} gameweeks={gameweeks} />
      </section>
    </div>
  );
}
