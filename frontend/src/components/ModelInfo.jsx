import React, { useMemo } from "react";
import katex from "katex";
import "katex/dist/katex.min.css";

function Tex({ children, block = false }) {
  const html = useMemo(
    () => katex.renderToString(children, { throwOnError: false, displayMode: block }),
    [children, block]
  );
  if (block) {
    return <div className="formula" dangerouslySetInnerHTML={{ __html: html }} />;
  }
  return <span dangerouslySetInnerHTML={{ __html: html }} />;
}

const RAW = String.raw;

const componentRows = [
  {
    name: "Appearance",
    points: RAW`2\,p_{start} + p_{sub}`,
    note: RAW`\text{2 pts for a start, 1 pt for a substitute appearance}`,
  },
  {
    name: "Goals",
    points: RAW`w^{goal}_{pos}\, xG_{90}\, M_{att}\, f_{min}`,
    note: RAW`w^{goal}_{pos} = 10 / 6 / 5 / 4 \text{ for GKP / DEF / MID / FWD}`,
  },
  {
    name: "Assists",
    points: RAW`3\, xA_{90}\, M_{att}\, f_{min}`,
    note: RAW`\text{3 pts per assist}`,
  },
  {
    name: "Clean sheet",
    points: RAW`w^{cs}_{pos}\, e^{-\lambda_{GA}}\, f_{min}`,
    note: RAW`w^{cs}_{pos} = 4 / 4 / 1 / 0 \text{ for GKP / DEF / MID / FWD}`,
  },
  {
    name: "Saves",
    points: RAW`\left(\frac{S_{90}}{3} + 5\,\frac{\text{pen saves}}{m_{season}/90}\right) f_{min}`,
    note: RAW`\text{1 pt per 3 saves, 5 pts per penalty saved}`,
  },
  {
    name: "Defensive contribution",
    points: RAW`2\,\Pr(X \ge \tau)\, f_{min}`,
    note: RAW`X \sim \mathrm{Poisson}(D_{90}),\ \tau = 10 \text{ for DEF},\ 12 \text{ for MID/FWD}`,
  },
  {
    name: "Bonus",
    points: RAW`B_{90}\, f_{min}`,
    note: RAW`\text{Bonus points per 90 minutes}`,
  },
  {
    name: "Cards, own goals, missed pens",
    points: RAW`-\frac{y + 3r + 2o + 2p}{m_{season}/90}\, f_{min}`,
    note: RAW`\text{yellow, red, own goals, penalties missed}`,
  },
  {
    name: "Goals conceded",
    points: RAW`-\mathbb{E}\!\left[\left\lfloor X/2 \right\rfloor\right] f_{min}`,
    note: RAW`X \sim \mathrm{Poisson}(\lambda_{GA}),\ \text{GKP/DEF only, } -1 \text{ per 2 conceded}`,
  },
];

export default function ModelInfo() {
  return (
    <article className="doc">
      <div className="doc-intro">
        <h2>How the model works</h2>
        <p>
          Every gameweek the model projects each player&apos;s expected FPL points from the public
          FPL API, then solves an integer program to pick a legal 15-man squad, starting XI and
          captain. The projection is saved as a snapshot before the deadline; once the gameweek
          finishes the same squad is scored with actual points (autosubs and captain doubling
          included) and compared with the gameweek average and the hindsight best possible XI.
        </p>
      </div>

      <section className="doc-section">
        <h3>Data</h3>
        <ul>
          <li>
            <code>bootstrap-static</code> — players, teams, positions, prices, season rates
            (xG/90, xA/90, xGC/90, saves/90, defensive contributions/90, bonus, minutes, starts),
            availability (<code>chance_of_playing_next_round</code>, <code>status</code>) and
            fixture difficulty.
          </li>
          <li>
            <code>fixtures</code> — fixtures by gameweek, difficulty and match scores for finished
            games.
          </li>
          <li>
            <code>event/&#123;gw&#125;/live</code> — per-player stats and points for every finished
            gameweek (xG, xA, saves, defensive contributions, bonus, minutes, starts).
          </li>
        </ul>
        <p>
          Requests go through a cached client (memory and disk,{" "}
          <code>~/.cache/fpl</code>): 5 minute cache by default, and 24 hour cache for
          data-checked finished gameweeks.
        </p>
      </section>

      <section className="doc-section">
        <h3>1. Player rates: season plus recent form</h3>
        <p>
          Season per-90 rates come from <code>bootstrap-static</code>. Recent form is rebuilt from
          finished gameweeks with exponential decay and a 4 gameweek half-life:
        </p>
        <Tex block>{RAW`w_g = 2^{-(t - 1 - g) / 4}`}</Tex>
        <p>
          where <Tex>{RAW`t`}</Tex> is the target gameweek and <Tex>{RAW`g`}</Tex> a finished
          gameweek. For rate stats (xG, xA, saves, defensive contributions, bonus) the recent
          rate is minutes-weighted:
        </p>
        <Tex block>{RAW`r^{rec} = 90\,\frac{\sum_g w_g\, s_g}{\sum_g w_g\, m_g}`}</Tex>
        <p>and start rate / minutes share are game-weighted:</p>
        <Tex block>{RAW`\hat{s}^{rec} = \frac{\sum_g w_g\,\mathbb{1}[\text{start}_g]}{\sum_g w_g}, \qquad \hat{m}^{rec} = \frac{\sum_g w_g\, m_g}{90\sum_g w_g}`}</Tex>
        <p>
          Recent and season rates are blended with a prior of 3 full games, so small samples stay
          stable:
        </p>
        <Tex block>{RAW`\hat r = \frac{W_{rec}\, r^{rec} + 3\, r^{season}}{W_{rec} + 3}, \qquad W_{rec} = \frac{\sum_g w_g\, m_g}{90}`}</Tex>
        <p>
          The same shrinkage (with <Tex>{RAW`\sum_g w_g`}</Tex>) is used for the start rate and
          minutes share.
        </p>
      </section>

      <section className="doc-section">
        <h3>2. Team strength from results</h3>
        <p>
          For each team <Tex>{RAW`i`}</Tex>, home and away goals scored/conceded are averaged and
          shrunk toward the league average <Tex>{RAW`\bar g`}</Tex> with a prior of 5 matches:
        </p>
        <Tex block>{RAW`\hat a_i^{H} = \frac{GF_i^{H} + 5\bar g}{G_i^{H} + 5}, \qquad \hat d_i^{H} = \frac{GA_i^{H} + 5\bar g}{G_i^{H} + 5}`}</Tex>
        <p>
          (analogously for away), where <Tex>{RAW`\bar g = \frac{\sum (\text{home goals} + \text{away goals})}{2 \cdot \text{matches}}`}</Tex>.
          For a player from team <Tex>{RAW`i`}</Tex> playing team <Tex>{RAW`j`}</Tex> at home:
        </p>
        <Tex block>{RAW`M_{att} = \mathrm{clip}\!\left(\frac{\hat d_j^{A}}{\bar g},\, 0.6,\, 1.6\right)`}</Tex>
        <Tex block>{RAW`\lambda_{GA} = \mathrm{clip}\!\left(0.5\,\frac{\hat d_i^{H}\,\hat a_j^{A}}{\bar g} + 0.5\, xGC_i\,\frac{a_j}{a_{league}},\, 0.2,\, 4.0\right)`}</Tex>
        <p>
          where <Tex>{RAW`xGC_i`}</Tex> is team <Tex>{RAW`i`}</Tex>&apos;s median{" "}
          <code>expected_goals_conceded_per_90</code> from the bootstrap and{" "}
          <Tex>{RAW`a_j, a_{league}`}</Tex> are the static FPL attack strengths. When no match
          results exist yet (start of a season) the static FPL strengths are used instead.
        </p>
      </section>

      <section className="doc-section">
        <h3>3. Expected points for one fixture</h3>
        <p>
          With <Tex>{RAW`c`}</Tex> = <code>chance_of_playing_next_round / 100</code>,{" "}
          <Tex>{RAW`\hat s`}</Tex> the blended start rate and <Tex>{RAW`\hat m`}</Tex> the blended
          minutes share:
        </p>
        <Tex block>{RAW`p_{start} = c\,\hat s, \qquad f_{min} = c\,\hat m, \qquad p_{sub} = \max\!\left(0,\, \min(1 - p_{start},\, f_{min} - p_{start})\right)`}</Tex>
        <div className="table-wrap">
          <table className="formula-table">
            <thead>
              <tr>
                <th>Component</th>
                <th>Expected points</th>
                <th>Note</th>
              </tr>
            </thead>
            <tbody>
              {componentRows.map((row) => (
                <tr key={row.name}>
                  <td>{row.name}</td>
                  <td>
                    <Tex>{row.points}</Tex>
                  </td>
                  <td className="muted">
                    <Tex>{row.note}</Tex>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          Bonus, cards and penalty-save terms use season totals and are zeroed below 180 minutes
          of season data. Players whose team has no finished game yet (or who have 0 minutes) fall
          back to FPL&apos;s <code>ep_next</code> scaled by availability.
        </p>
      </section>

      <section className="doc-section">
        <h3>4. Horizon</h3>
        <p>
          With <code>--horizon H</code> (default 1), gameweeks are blended with a 0.85 decay:
        </p>
        <Tex block>{RAW`E_i = \frac{\sum_{h=0}^{H-1} 0.85^{h}\, E_{i,t+h}}{\sum_{h=0}^{H-1} 0.85^{h}}`}</Tex>
      </section>

      <section className="doc-section">
        <h3>5. Squad optimisation</h3>
        <p>
          Binary variables <Tex>{RAW`q_i`}</Tex> (in squad), <Tex>{RAW`s_i`}</Tex> (starting) and{" "}
          <Tex>{RAW`c_i`}</Tex> (captain) for every selectable player <Tex>{RAW`i`}</Tex>. The
          objective maximises expected points with the captain doubled:
        </p>
        <Tex block>{RAW`\max \sum_i xp_i\, s_i + \sum_i xp_i\, c_i - 10^{-6}\sum_i cost_i\, q_i`}</Tex>
        <p>subject to:</p>
        <Tex block>{RAW`\sum_i q_i = 15, \qquad \sum_i s_i = 11, \qquad \sum_i c_i = 1`}</Tex>
        <Tex block>{RAW`\sum_{i \in \text{GKP}} q_i = 2, \quad \sum_{i \in \text{DEF}} q_i = 5, \quad \sum_{i \in \text{MID}} q_i = 5, \quad \sum_{i \in \text{FWD}} q_i = 3`}</Tex>
        <Tex block>{RAW`\sum_{i \in \text{GKP}} s_i = 1, \quad 3 \le \sum_{i \in \text{DEF}} s_i \le 5, \quad 2 \le \sum_{i \in \text{MID}} s_i \le 5, \quad 1 \le \sum_{i \in \text{FWD}} s_i \le 3`}</Tex>
        <Tex block>{RAW`\sum_{i \in \text{team } k} q_i \le 3 \ \ \forall k, \qquad \sum_i cost_i\, q_i \le 1000`}</Tex>
        <Tex block>{RAW`s_i \le q_i, \qquad c_i \le s_i`}</Tex>
        <p>
          Costs are in tenths of a million (£100.0m = 1000). The problem is solved exactly with
          SciPy&apos;s HiGHS MILP solver (<code>scipy.optimize.milp</code>, zero optimality gap).
          The vice-captain is the highest-projected remaining starter.
        </p>
      </section>


      <section className="doc-section">
        <h3>6. Risk appetite</h3>
        <p>
          The optimiser uses a risk appetite <Tex>{RAW`\lambda \in [0, 1]`}</Tex>,{" "}
          <strong>0.5 by default</strong>, and scores every player as:
        </p>
        <Tex block>{RAW`s_i(\lambda) = E_i + \lambda\,\max(0,\, C_i - E_i)`}</Tex>
        <p>
          where <Tex>{RAW`E_i`}</Tex> is the projected points and <Tex>{RAW`C_i`}</Tex> is the
          player&apos;s ceiling: the 90th percentile of their actual points per finished gameweek
          this season (falling back to <Tex>{RAW`E_i`}</Tex> when there is no history). The MILP
          maximises{" "}
          <Tex>{RAW`\sum_i s_i(\lambda)\, s_i + \sum_i E_i\, c_i`}</Tex> instead of{" "}
          <Tex>{RAW`\sum_i E_i\, s_i + \sum_i E_i\, c_i`}</Tex>, so a higher{" "}
          <Tex>{RAW`\lambda`}</Tex> trades a little expected points for players with more upside.
          The captain coefficient stays at <Tex>{RAW`E_i`}</Tex>, so the armband always goes to the
          highest expected-points starter and never to a punt pick. Reported projections and
          actual points still use the true expected points <Tex>{RAW`E_i`}</Tex>.
        </p>
        <p>
          At <Tex>{RAW`\lambda = 0`}</Tex> the objective is pure expected points; at{" "}
          <Tex>{RAW`\lambda = 1`}</Tex> it chases historical ceilings. The default of 0.5 can be
          changed with <code>--risk</code> on <code>fpl optimise</code>,{" "}
          <code>fpl snapshot</code> or <code>fpl ui</code> (or <code>FPL_RISK</code>). Snapshots
          store the risk used: starting players with the largest{" "}
          <Tex>{RAW`\lambda\,(C_i - E_i)`}</Tex> are highlighted as punt picks on the pitch.
        </p>
      </section>

      <section className="doc-section">
        <h3>7. Benchmarks</h3>
        <ul>
          <li>
            <strong>Best possible XI</strong> (the ceiling) — the same starting XI and captain
            constraints without the budget limit, using actual points <Tex>{RAW`y_i`}</Tex>:
            <Tex block>{RAW`\max \sum_i y_i\, s_i + \sum_i y_i\, c_i`}</Tex>
          </li>
          <li>
            <strong>Best £100m squad</strong> — the full squad optimiser above solved with actual
            points <Tex>{RAW`y_i`}</Tex> (budget and club limit included).
          </li>
          <li>
            <strong>Average manager</strong> — FPL&apos;s <code>average_entry_score</code> for the
            gameweek.
          </li>
        </ul>
      </section>

      <section className="doc-section">
        <h3>8. Scoring and diagnostics</h3>
        <p>
          Automatic substitutions follow FPL rules: a starter with 0 minutes is replaced by the
          first bench player of the same type (GK only by the bench GK) that keeps a valid
          formation (1 GKP, 3–5 DEF, 2–5 MID, 1–3 FWD). If the captain played 0 minutes, the
          vice-captain&apos;s points are doubled:
        </p>
        <Tex block>{RAW`\text{Actual} = \sum_{i \in XI_{final}} y_i + y_{captain^{eff}}`}</Tex>
        <p>
          While a gameweek is live, a player whose club has not kicked off yet is labelled{" "}
          <em>Yet to play</em> instead of showing 0 points, and is excluded from automatic
          substitutions (and cannot lose the armband) until their fixture starts.
        </p>
        <p>
          Across every projected player (<Tex>{RAW`n = 691`}</Tex>) the dashboard reports:
        </p>
        <Tex block>{RAW`\mathrm{MAE} = \frac{1}{n}\sum_{i=1}^{n} |\hat y_i - y_i|, \qquad \mathrm{RMSE} = \sqrt{\frac{1}{n}\sum_{i=1}^{n} (\hat y_i - y_i)^2}`}</Tex>
        <p>
          the Spearman rank correlation <Tex>{RAW`\rho`}</Tex> between projected and actual
          points, and the average actual points of the model&apos;s top-20 projected players. A
          snapshot created after the gameweek deadline is flagged <em>post-hoc</em> because it used
          data from the gameweek itself.
        </p>
        <p>
          The Accuracy tab (<code>/api/accuracy</code>) aggregates these diagnostics per finished
          gameweek and exposes player-level samples for the predicted-vs-actual scatter,
          calibration curve, MAE/RMSE/Spearman/top-20 trends, residuals by position and price band,
          and biggest misses.
        </p>
      </section>

      <section className="doc-section">
        <h3>9. Weekly tracking and auto-refresh</h3>
        <ul>
          <li>
            The dashboard server automatically records the optimised squad for each gameweek as it
            becomes the next one, keeping one snapshot per gameweek in <code>data/fpl.sqlite</code>{" "}
            (<code>FPL_DATA_DIR</code>). The next gameweek&apos;s squad is only launched once the
            current gameweek is over (never while it is still being played, and never after the
            target deadline), and existing pre-deadline snapshots are refreshed as projections
            change.
          </li>
          <li>
            Refresh cadence is adaptive: every 5 minutes while the current gameweek is being
            played, every 10 minutes while FPL finalises the data check, and every 6 hours
            otherwise (<code>FPL_REFRESH_INTERVAL</code>). The browser polls on the same rhythm.
          </li>
          <li>
            Once a gameweek finishes, the next check picks up the actual points for the saved
            squad and the comparison is updated automatically.
          </li>
          <li>
            <code>/api/refresh</code> forces an immediate fetch and auto-snapshot, which is handy
            for an external cron job when the server sleeps between requests.
          </li>
          <li>
            A gameweek that had no snapshot before its deadline is never fabricated; it is simply
            not tracked.
          </li>
        </ul>
      </section>

      <section className="doc-section">
        <h3>10. What limits the score</h3>
        <ul>
          <li>
            The best possible XI is a perfect-hindsight maximum over ~690 players each gameweek
            (usually 130–150 points). Expected points per player are 4–7, so the gap is mostly the
            variance between the mean and the realised maximum, not a constraint bug.
          </li>
          <li>
            The projection ignores transfers, chips, multi-week squad planning, set-piece
            duties and player-level rotation news beyond <code>chance_of_playing</code>.
          </li>
          <li>
            Natural next steps: a learned player-level model (Poisson / negative-binomial GLMs or
            gradient boosting on multi-season data), a dedicated minutes model, penalty and
            set-piece boosts, captaincy ceiling rather than mean, and Monte Carlo simulation
            of the gameweek distribution.
          </li>
        </ul>
      </section>
    </article>
  );
}
