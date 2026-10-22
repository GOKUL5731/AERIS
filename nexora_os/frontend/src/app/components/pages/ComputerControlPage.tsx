import React, { useCallback, useEffect, useMemo, useState } from "react";
import { CheckCircle2, Eye, Keyboard, Monitor, Play, RefreshCw, ShieldAlert, Sparkles } from "lucide-react";
import { AERISApi, type ComputerPlan, type ComputerRunResult, type ComputerWorld } from "../../../api/client";
import { useAERIS } from "../../../context/AERISContext";

function text(value: unknown, fallback = "—") {
  if (value === undefined || value === null || value === "") return fallback;
  return String(value);
}

export function ComputerControlPage() {
  const { connected } = useAERIS();
  const [goal, setGoal] = useState("open notepad and type Hello from AERIS");
  const [world, setWorld] = useState<ComputerWorld>({});
  const [plan, setPlan] = useState<ComputerPlan | null>(null);
  const [result, setResult] = useState<ComputerRunResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const observe = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const next = await AERISApi.computerObserve(false);
      setWorld(next);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    observe();
  }, [observe]);

  const makePlan = async () => {
    setLoading(true);
    setError("");
    setResult(null);
    try {
      const next = await AERISApi.computerPlan(goal);
      setPlan(next);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const run = async (confirmed = false) => {
    setLoading(true);
    setError("");
    try {
      const next = await AERISApi.computerRun(goal, confirmed, 5);
      setResult(next);
      setPlan(next.plan ?? plan);
      if (next.world) setWorld(next.world);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const activeWindow = world.active_window;
  const windows = useMemo(() => (world.windows ?? []).slice(0, 8), [world.windows]);
  const needsConfirmation = result?.status === "READY_TO_EXECUTE" || plan?.protected;

  return (
    <div className="g-page aeris-computer-page">
      <section className="g-page-hero aeris-simple-hero">
        <div>
          <p className="g-eyebrow">AERIS Computer Agent</p>
          <h1>Operate the computer with observe, plan, act, and verify.</h1>
          <p>
            AERIS uses app/window connectors first, keyboard fallback second, and blocks protected actions until you confirm.
          </p>
        </div>
        <button onClick={observe} disabled={loading} className="g-secondary-action">
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          Observe
        </button>
      </section>

      {error && (
        <div className="g-empty-inline" role="alert">
          <ShieldAlert className="h-5 w-5" />
          <p>{error}</p>
        </div>
      )}

      <section className="g-panel aeris-goal-panel">
        <div className="g-section-heading">
          <span>Goal</span>
          <small>{connected ? "runtime connected" : "runtime offline"}</small>
        </div>
        <div className="aeris-command-line">
          <Sparkles className="h-5 w-5" />
          <input
            value={goal}
            onChange={(event) => setGoal(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") makePlan();
            }}
            placeholder="Tell AERIS what to do on this computer"
          />
        </div>
        <div className="aeris-button-row">
          <button onClick={makePlan} disabled={loading || !goal.trim()} className="g-secondary-action">
            <Eye className="h-4 w-4" />
            Plan only
          </button>
          <button onClick={() => run(false)} disabled={loading || !goal.trim()} className="g-primary-action">
            <Play className="h-4 w-4" />
            Run verified
          </button>
          {needsConfirmation && (
            <button onClick={() => run(true)} disabled={loading || !goal.trim()} className="g-danger-action">
              <ShieldAlert className="h-4 w-4" />
              Confirm protected run
            </button>
          )}
        </div>
      </section>

      <section className="g-card-grid g-card-grid-three">
        <article className="g-system-card">
          <div className="g-card-topline"><span className="g-card-icon"><Monitor className="h-4 w-4" /></span></div>
          <h2>Active window</h2>
          <p>{text(activeWindow?.title, "No focused window")}</p>
          <small>{text(activeWindow?.process_name)}</small>
        </article>
        <article className="g-system-card">
          <div className="g-card-topline"><span className="g-card-icon"><Keyboard className="h-4 w-4" /></span></div>
          <h2>Selected action</h2>
          <p>{text(plan?.selected?.action)}</p>
          <small>{text(plan?.selected?.reason, "Create a plan to see the action")}</small>
        </article>
        <article className="g-system-card">
          <div className="g-card-topline"><span className="g-card-icon"><CheckCircle2 className="h-4 w-4" /></span></div>
          <h2>Verification</h2>
          <p>{text(result?.status, "Waiting")}</p>
          <small>{text(result?.message, "No run yet")}</small>
        </article>
      </section>

      <section className="g-split-layout">
        <div className="g-panel">
          <div className="g-section-heading">
            <span>Plan</span>
            <small>{plan?.protected ? "protected" : "safe preview"}</small>
          </div>
          {!plan ? (
            <div className="g-empty-inline">
              <Eye className="h-6 w-6" />
              <p>Plan a goal to see scored candidate actions.</p>
            </div>
          ) : (
            <div className="aeris-stack">
              {plan.protected && (
                <div className="g-empty-inline">
                  <ShieldAlert className="h-5 w-5" />
                  <p>This goal contains a protected action. AERIS will not execute it without confirmation.</p>
                </div>
              )}
              {plan.candidates.map((candidate, index) => (
                <div className="g-action-row" key={`${candidate.action}-${index}`}>
                  <span>{text(candidate.action)} · {text(candidate.connector)}</span>
                  <small>score {text(candidate.score)}</small>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="g-panel">
          <div className="g-section-heading">
            <span>Execution evidence</span>
            <small>{result?.steps?.length ?? 0} steps</small>
          </div>
          {!result ? (
            <div className="g-empty-inline">
              <Play className="h-6 w-6" />
              <p>Run a goal to see action and verification evidence.</p>
            </div>
          ) : (
            <div className="aeris-stack">
              {(result.steps ?? []).map((step, index) => (
                <div className="g-event-list-item" key={index}>
                  <strong>{text((step.action as Record<string, unknown> | undefined)?.action)}</strong>
                  <small>{JSON.stringify(step.verification ?? {}).slice(0, 220)}</small>
                </div>
              ))}
              {result.status === "READY_TO_EXECUTE" && (
                <div className="g-empty-inline">
                  <ShieldAlert className="h-5 w-5" />
                  <p>{result.message}</p>
                </div>
              )}
            </div>
          )}
        </div>
      </section>

      <section className="g-panel">
        <div className="g-section-heading">
          <span>Observed windows</span>
          <small>{world.windows?.length ?? 0} total</small>
        </div>
        <div className="g-card-grid g-card-grid-three">
          {windows.map((window, index) => (
            <article key={`${window.pid}-${index}`} className="g-system-card">
              <h2>{text(window.title, "Untitled")}</h2>
              <p>{text(window.process_name)}</p>
              <small>{window.focused ? "focused" : `${text(window.width)}×${text(window.height)}`}</small>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
