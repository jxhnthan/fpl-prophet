import React, { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { fetchAccuracy, fetchGameweek, fetchPlayers, fetchSummary } from "./api.js";
import AccuracyPanel from "./components/AccuracyPanel.jsx";
import CumulativeChart from "./components/CumulativeChart.jsx";
import GameweekDetail from "./components/GameweekDetail.jsx";
import GameweekTable from "./components/GameweekTable.jsx";
import PlayersTable from "./components/PlayersTable.jsx";
import SummaryCards from "./components/SummaryCards.jsx";

const ModelInfo = lazy(() => import("./components/ModelInfo.jsx"));

const LIVE_POLL_MS = 5 * 60 * 1000;
const IDLE_POLL_MS = 6 * 60 * 60 * 1000;

export default function App() {
  const [tab, setTab] = useState("overview");
  const [summary, setSummary] = useState(null);
  const [players, setPlayers] = useState(null);
  const [accuracy, setAccuracy] = useState(null);
  const [selectedGw, setSelectedGw] = useState(null);
  const [detail, setDetail] = useState(null);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState(null);
  const selectedRef = useRef(null);
  const lastLoadedRef = useRef(null);
  const toastTimer = useRef(null);

  useEffect(() => {
    selectedRef.current = selectedGw;
  }, [selectedGw]);

  const notify = useCallback((message, isError = false) => {
    setToast({ message, isError });
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 3500);
  }, []);

  const loadSummary = useCallback(async (refresh = false, autoSelect = false) => {
    const data = await fetchSummary(refresh);
    lastLoadedRef.current = Date.now();
    setSummary(data);
    if (autoSelect) {
      const latest = data.gameweeks.length
        ? Math.max(...data.gameweeks.map((gw) => gw.gameweek))
        : null;
      setSelectedGw(latest);
    }
    return data;
  }, []);

  const loadPlayers = useCallback(async () => {
    setPlayers(await fetchPlayers(25));
  }, []);

  useEffect(() => {
    (async () => {
      try {
        await Promise.all([loadSummary(false, true), loadPlayers()]);
      } catch (error) {
        notify(error.message, true);
      }
    })();
  }, [loadSummary, loadPlayers, notify]);

  useEffect(() => {
    if (selectedGw === null) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const data = await fetchGameweek(selectedGw);
        if (!cancelled) setDetail(data);
      } catch (error) {
        if (!cancelled) notify(error.message, true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedGw, notify]);

  useEffect(() => {
    if (tab !== "accuracy") return;
    let cancelled = false;
    (async () => {
      try {
        const data = await fetchAccuracy(false);
        if (!cancelled) setAccuracy(data);
      } catch (error) {
        if (!cancelled) notify(error.message, true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [tab, notify]);

  const hasLiveGameweek = Boolean(
    summary?.gameweeks?.some((gw) => gw.is_current && !gw.finished)
  );

  useEffect(() => {
    const timer = setTimeout(async () => {
      try {
        await loadSummary(false, false);
        if (selectedRef.current !== null) {
          setDetail(await fetchGameweek(selectedRef.current));
        }
      } catch {
        /* keep last good data on transient errors */
      }
    }, hasLiveGameweek ? LIVE_POLL_MS : IDLE_POLL_MS);
    return () => clearTimeout(timer);
  }, [summary, hasLiveGameweek, loadSummary]);

  useEffect(() => {
    const onVisibilityChange = () => {
      const stale =
        lastLoadedRef.current === null || Date.now() - lastLoadedRef.current > LIVE_POLL_MS;
      if (document.visibilityState !== "visible" || !stale) return;
      loadSummary(false, false)
        .then(() => {
          if (selectedRef.current !== null) return fetchGameweek(selectedRef.current);
          return null;
        })
        .then((data) => {
          if (data) setDetail(data);
        })
        .catch(() => {
          /* keep last good data on transient errors */
        });
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => document.removeEventListener("visibilitychange", onVisibilityChange);
  }, [loadSummary]);

  const handleRefresh = async () => {
    setBusy(true);
    try {
      // One refresh call repopulates the server cache; the detail and player
      // requests below are served from it without another FPL round trip.
      await loadSummary(true, false);
      const detailPromise =
        selectedGw !== null ? fetchGameweek(selectedGw) : Promise.resolve(null);
      const accuracyPromise =
        tab === "accuracy" ? fetchAccuracy(false) : Promise.resolve(null);
      const [, detailData, accuracyData] = await Promise.all([
        loadPlayers(),
        detailPromise,
        accuracyPromise,
      ]);
      if (detailData) setDetail(detailData);
      if (accuracyData) setAccuracy(accuracyData);
      notify("Data refreshed");
    } catch (error) {
      notify(error.message, true);
    } finally {
      setBusy(false);
    }
  };

  const deadline = summary?.next_deadline
    ? new Date(summary.next_deadline).toLocaleString()
    : "…";

  return (
    <>
      <header className="topbar">
        <div>
          <h1>FPL Prophet</h1>
          <p className="subtitle">
            {summary
              ? `Next deadline: GW${summary.next_gameweek} \\ ${deadline} \\ ${
                  hasLiveGameweek
                    ? "live updates every 5 min"
                    : "auto-updates every 6h"
                }`
              : "Loading…"}
          </p>
        </div>
        <nav className="tabs" aria-label="Views">
          <button
            type="button"
            className={tab === "overview" ? "active" : ""}
            onClick={() => setTab("overview")}
          >
            Overview
          </button>
          <button
            type="button"
            className={tab === "accuracy" ? "active" : ""}
            onClick={() => setTab("accuracy")}
          >
            Accuracy
          </button>
          <button
            type="button"
            className={tab === "model" ? "active" : ""}
            onClick={() => setTab("model")}
          >
            Model
          </button>
        </nav>
        {tab !== "model" && (
          <div className="actions">
            {summary?.last_refreshed_at && (
              <span
                className="last-refreshed"
                title={new Date(summary.last_refreshed_at).toLocaleString()}
              >
                Last refreshed{" "}
                <time dateTime={summary.last_refreshed_at}>
                  {new Date(summary.last_refreshed_at).toLocaleTimeString([], {
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </time>
              </span>
            )}
            <button type="button" className="btn ghost" onClick={handleRefresh} disabled={busy}>
              {busy ? "Refreshing…" : "Refresh"}
            </button>
          </div>
        )}
      </header>

      <main>
        {tab === "model" ? (
          <Suspense fallback={<p className="muted">Loading model documentation…</p>}>
            <ModelInfo />
          </Suspense>
        ) : tab === "accuracy" ? (
          accuracy ? (
            <AccuracyPanel data={accuracy} />
          ) : (
            <p className="muted">Loading accuracy report…</p>
          )
        ) : !summary ? (
          <p className="muted">Loading dashboard…</p>
        ) : (
          <>
            <SummaryCards summary={summary} />

            <section className="panel">
              <div className="panel-head">
                <h2>Cumulative points</h2>
              </div>
              <CumulativeChart gameweeks={summary.gameweeks} />
            </section>

            <GameweekTable
              gameweeks={summary.gameweeks}
              selected={selectedGw}
              onSelect={setSelectedGw}
              nextGameweek={summary.next_gameweek}
            />

            {detail && (
              <GameweekDetail detail={detail} onClose={() => setSelectedGw(null)} />
            )}

            <PlayersTable data={players} />
          </>
        )}
      </main>

      {toast && (
        <div className={`toast show ${toast.isError ? "error" : ""}`}>{toast.message}</div>
      )}
    </>
  );
}
