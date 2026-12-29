import React from "react";
import { deltaClass, percent, signed } from "../format.js";

export default function SummaryCards({ summary }) {
  const totals = summary.totals;
  const vsAverage = totals.actual - totals.average;
  const vsBest = totals.actual - totals.best_xi;
  const vsPredicted = totals.actual - totals.predicted;

  const cards = [
    {
      label: "Model actual",
      value: totals.actual,
      sub: `${totals.finished} finished GW${totals.finished === 1 ? "" : "s"}`,
    },
    {
      label: "Model predicted",
      value: totals.predicted.toFixed(1),
      sub: `Δ ${signed(vsPredicted, 1)} (${percent(totals.pct_predicted)}) vs predicted`,
      tone: totals.finished ? deltaClass(vsPredicted) : "neutral",
    },
    {
      label: "Average manager",
      value: totals.average,
      sub: `Δ ${signed(vsAverage)} (${percent(totals.pct_average)}) vs average`,
      tone: totals.finished ? deltaClass(vsAverage) : "neutral",
    },
    {
      label: "Improvement vs average",
      value: totals.finished ? percent(totals.pct_average) : "—",
      sub: `${signed(vsAverage)} pts over the average`,
      tone: totals.finished ? deltaClass(vsAverage) : "neutral",
    },
    {
      label: "Best possible XI",
      value: totals.best_xi.toFixed(0),
      sub: `Δ ${signed(vsBest, 1)} (${percent(totals.pct_best)}) vs ceiling`,
      tone: totals.finished ? deltaClass(vsBest) : "neutral",
    },
  ];

  return (
    <section className="cards">
      {cards.map((card) => (
        <div className="card" key={card.label}>
          <div className="card-label">{card.label}</div>
          <div className={`card-value ${card.tone || ""}`}>{card.value}</div>
          <div className="card-sub">{card.sub}</div>
        </div>
      ))}
    </section>
  );
}
