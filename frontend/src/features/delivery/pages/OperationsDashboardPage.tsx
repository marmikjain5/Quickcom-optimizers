import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw, Wifi, WifiOff } from "lucide-react";
import { deliveryApi } from "../api";
import { AnalyticsAndScenarios } from "../components/AnalyticsAndScenarios";
import { DeliveryMap } from "../components/DeliveryMap";
import { DisruptionsAndReassign } from "../components/DisruptionsAndReassign";
import { GatePickupPanel } from "../../gate-pickup/GatePickupPanel";
import type {
  ActiveDelivery,
  EvaluateReassignmentResponse,
  HandoverResponse,
  Incident,
  LiveSimState,
  NetworkData,
  RecoveryAnalytics,
  Rider,
  ScenarioMatrixResult,
} from "../types";

export const OperationsDashboardPage: React.FC = () => {
  const [network, setNetwork] = useState<NetworkData | null>(null);
  const [riders, setRiders] = useState<Rider[]>([]);
  const [deliveries, setDeliveries] = useState<ActiveDelivery[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [analytics, setAnalytics] = useState<RecoveryAnalytics | null>(null);
  const [liveState, setLiveState] = useState<LiveSimState | null>(null);
  const [scenarioResult, setScenarioResult] = useState<ScenarioMatrixResult | null>(null);

  const [selectedStoreId, setSelectedStoreId] = useState<number | null>(null);
  const [onlyAtRisk, setOnlyAtRisk] = useState<boolean>(false);
  const [selectedOrderId, setSelectedOrderId] = useState<number | null>(null);
  const [evaluation, setEvaluation] = useState<EvaluateReassignmentResponse | null>(null);
  const [lastHandover, setLastHandover] = useState<HandoverResponse | null>(null);

  const [selectedScenario, setSelectedScenario] = useState<string>("heavy_traffic");
  const [selectedSeed, setSelectedSeed] = useState<number>(42);
  const [speedFactor, setSpeedFactor] = useState<number>(10);

  const [loading, setLoading] = useState<boolean>(true);
  const [actionLoading, setActionLoading] = useState<boolean>(false);
  const [simLoading, setSimLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [wsConnected, setWsConnected] = useState<boolean>(false);

  const loadAll = useCallback(async () => {
    try {
      const [netRes, rRes, delRes, incRes, anaRes, liveRes] = await Promise.all([
        deliveryApi.getNetwork(),
        deliveryApi.getRiders(selectedStoreId ? { store_id: selectedStoreId } : undefined),
        deliveryApi.getActiveDeliveries({
          store: selectedStoreId || undefined,
          at_risk: onlyAtRisk ? true : undefined,
        }),
        deliveryApi.getIncidents(),
        deliveryApi.getRecoveryAnalytics(),
        deliveryApi.getLiveSimState(),
      ]);
      setNetwork(netRes);
      setRiders(rRes);
      setDeliveries(delRes);
      setIncidents(incRes);
      setAnalytics(anaRes);
      setLiveState(liveRes);
      if (selectedStoreId === null && netRes.stores.length > 0) {
        setSelectedStoreId(netRes.stores[0].id);
      }
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load delivery operations data");
    } finally {
      setLoading(false);
    }
  }, [onlyAtRisk, selectedStoreId]);

  useEffect(() => {
    loadAll();
    deliveryApi
      .getLatestScenarios()
      .then(setScenarioResult)
      .catch(() => {});
  }, [loadAll]);

  // WebSocket live updates with automatic reconnect and polling fallback
  useEffect(() => {
    let ws: WebSocket | null = null;
    let pollTimer: number | null = null;
    let reconnectTimer: number | null = null;
    let closed = false;

    const startPolling = () => {
      if (pollTimer === null) {
        pollTimer = window.setInterval(() => {
          loadAll();
        }, 3000);
      }
    };

    const connect = () => {
      if (closed) return;
      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      const wsUrl = `${proto}://${window.location.host}/ws/operations`;
      try {
        ws = new WebSocket(wsUrl);
        ws.onopen = () => {
          setWsConnected(true);
          if (pollTimer !== null) {
            window.clearInterval(pollTimer);
            pollTimer = null;
          }
        };
        ws.onmessage = () => {
          loadAll();
        };
        ws.onclose = () => {
          setWsConnected(false);
          startPolling();
          if (!closed) {
            reconnectTimer = window.setTimeout(connect, 4000);
          }
        };
        ws.onerror = () => {
          setWsConnected(false);
          startPolling();
        };
      } catch {
        setWsConnected(false);
        startPolling();
      }
    };

    connect();
    return () => {
      closed = true;
      if (ws) ws.close();
      if (pollTimer !== null) window.clearInterval(pollTimer);
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
    };
  }, [loadAll]);

  const handleEvaluateOrder = async (orderId: number) => {
    setSelectedOrderId(orderId);
    setActionLoading(true);
    try {
      const res = await deliveryApi.evaluateReassignment(orderId);
      setEvaluation(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to evaluate reassignment");
    } finally {
      setActionLoading(false);
    }
  };

  const handleExecuteReassign = async (
    orderId: number,
    riderId?: number | null,
    handoverNodeId?: number | null,
    overrideEscalated = false
  ) => {
    setActionLoading(true);
    try {
      const res = await deliveryApi.reassignDelivery(orderId, {
        replacement_rider_id: riderId,
        handover_node_id: handoverNodeId,
        override_escalated: overrideEscalated,
      });
      setLastHandover(res);
      await loadAll();
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to execute handover");
    } finally {
      setActionLoading(false);
    }
  };

  const handleResolveIncident = async (incidentId: number) => {
    setActionLoading(true);
    try {
      await deliveryApi.resolveIncident(incidentId);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resolve incident");
    } finally {
      setActionLoading(false);
    }
  };

  const handleStartLive = async () => {
    setSimLoading(true);
    try {
      const st = await deliveryApi.startLiveSim({
        scenario: selectedScenario,
        seed: selectedSeed,
        speed_factor: speedFactor,
      });
      setLiveState(st);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start live simulation");
    } finally {
      setSimLoading(false);
    }
  };

  const handleInjectIncident = async (incidentType: string) => {
    setSimLoading(true);
    try {
      await deliveryApi.createIncident({ incident_type: incidentType, auto_recover: true });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to inject incident");
    } finally {
      setSimLoading(false);
    }
  };

  const handleRunScenarioCompare = async () => {
    setSimLoading(true);
    try {
      const res = await deliveryApi.runScenarios({
        scenario: selectedScenario,
        seed: selectedSeed,
      });
      setScenarioResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run scenario benchmark");
    } finally {
      setSimLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Header & Store Filter */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">
            Live Delivery Recovery &amp; Operations Center
          </h1>
          <p className="text-xs text-slate-500">
            Feature 04 · Autonomous Disruption Detection, Road-ETA Rerouting &amp; Safe Handover
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <span
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold border ${
              wsConnected
                ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                : "bg-amber-50 text-amber-800 border-amber-200"
            }`}
          >
            {wsConnected ? <Wifi className="w-3.5 h-3.5" /> : <WifiOff className="w-3.5 h-3.5" />}
            {wsConnected ? "Live WS Connected" : "Polling Fallback"}
          </span>

          <select
            aria-label="Dark Store Filter"
            value={selectedStoreId ?? ""}
            onChange={(e) => setSelectedStoreId(e.target.value ? Number(e.target.value) : null)}
            className="text-xs border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white"
          >
            <option value="">All Dark Stores</option>
            {(network?.stores || []).map((st) => (
              <option key={st.id} value={st.id}>
                {st.code} · {st.name} ({st.city})
              </option>
            ))}
          </select>

          <label className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={onlyAtRisk}
              onChange={(e) => setOnlyAtRisk(e.target.checked)}
              className="rounded border-slate-300 text-indigo-600"
            />
            At-Risk Only
          </label>

          <button
            type="button"
            onClick={loadAll}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800 font-medium">
          {error}
        </div>
      )}

      {loading ? (
        <div className="bg-white rounded-xl border border-slate-200 p-10 text-center text-sm text-slate-500">
          Loading city road network, fleet telemetry, and active deliveries...
        </div>
      ) : (
        <>
          <DeliveryMap
            network={network}
            riders={riders}
            deliveries={deliveries}
            selectedStoreId={selectedStoreId}
            selectedOrderId={selectedOrderId}
            candidates={evaluation?.candidates}
            onSelectOrder={handleEvaluateOrder}
          />

          <DisruptionsAndReassign
            incidents={incidents}
            deliveries={deliveries}
            selectedOrderId={selectedOrderId}
            evaluation={evaluation}
            lastHandover={lastHandover}
            actionLoading={actionLoading}
            onSelectOrder={handleEvaluateOrder}
            onEvaluateOrder={handleEvaluateOrder}
            onExecuteReassign={handleExecuteReassign}
            onResolveIncident={handleResolveIncident}
          />

          <AnalyticsAndScenarios
            analytics={analytics}
            liveState={liveState}
            scenarioResult={scenarioResult}
            selectedScenario={selectedScenario}
            selectedSeed={selectedSeed}
            speedFactor={speedFactor}
            simLoading={simLoading}
            onScenarioChange={setSelectedScenario}
            onSeedChange={setSelectedSeed}
            onSpeedChange={setSpeedFactor}
            onStartLiveSim={handleStartLive}
            onPauseLiveSim={async () => {
              const st = await deliveryApi.pauseLiveSim();
              setLiveState(st);
            }}
            onStopLiveSim={async () => {
              const st = await deliveryApi.stopLiveSim();
              setLiveState(st);
            }}
            onInjectIncident={handleInjectIncident}
            onRunScenarioCompare={handleRunScenarioCompare}
          />

          {/* Feature 06: Priority Delivery & Society Gate Pickup */}
          <GatePickupPanel storeId={selectedStoreId} />
        </>
      )}
    </div>
  );
};
