import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bell,
  BellOff,
  Calculator,
  Check,
  CheckCheck,
  Droplets,
  History,
  Plus,
  RefreshCw,
  ShieldAlert,
  Wifi,
  WifiOff,
} from "lucide-react";
import { api, getWebSocketUrl } from "./api";
import { playAlertChime } from "./sound";
import { BedCard } from "./components/BedCard";
import { InfusionModal } from "./components/InfusionModal";
import { DripCalculator } from "./components/DripCalculator";
import { HistorySettings } from "./components/HistorySettings";

export default function App() {
  const [activeTab, setActiveTab] = useState("dashboard"); // dashboard | calculator | history
  const [beds, setBeds] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [settings, setSettings] = useState(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [audioEnabled, setAudioEnabled] = useState(true);
  const [busyBedId, setBusyBedId] = useState(null);

  // Modal state
  const [modalOpen, setModalOpen] = useState(false);
  const [editingBed, setEditingBed] = useState(null);
  const [modalPrefill, setModalPrefill] = useState(null);

  const audioEnabledRef = useRef(audioEnabled);
  audioEnabledRef.current = audioEnabled;

  const upsertBed = useCallback((updatedBed) => {
    if (!updatedBed) return;
    setBeds((prev) => {
      const idx = prev.findIndex((b) => b.id === updatedBed.id || b.bed_id === updatedBed.bed_id);
      if (idx === -1) {
        return [...prev, updatedBed].sort((a, b) => a.bed_id.localeCompare(b.bed_id));
      }
      const next = [...prev];
      next[idx] = updatedBed;
      return next;
    });
  }, []);

  const loadInitialData = useCallback(async () => {
    try {
      const [bedsData, alertsData, settingsData] = await Promise.all([
        api.getBeds(),
        api.getAlerts({ limit: 100 }),
        api.getSettings(),
      ]);
      setBeds(bedsData);
      setAlerts(alertsData);
      setSettings(settingsData);
      setError("");
    } catch (err) {
      setError(err.message || "Unable to reach FlowSight backend.");
    } finally {
      setLoading(false);
    }
  }, []);

  // Initial REST load + Live WebSocket with automatic exponential reconnect
  useEffect(() => {
    loadInitialData();

    let ws = null;
    let reconnectTimer = null;
    let heartbeatTimer = null;
    let attempt = 0;
    let unmounted = false;

    const connect = () => {
      if (unmounted) return;
      try {
        ws = new WebSocket(getWebSocketUrl());
      } catch {
        scheduleReconnect();
        return;
      }

      ws.onopen = () => {
        attempt = 0;
        setWsConnected(true);
        setError("");
        heartbeatTimer = window.setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send("ping");
          }
        }, 20000);
      };

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.type === "snapshot") {
            setBeds(msg.beds || []);
            setAlerts(msg.alerts || []);
            if (msg.settings) setSettings(msg.settings);
            setLoading(false);
          } else if (msg.type === "telemetry_update") {
            if (msg.bed) upsertBed(msg.bed);
            if (msg.triggered_alerts && msg.triggered_alerts.length > 0) {
              setAlerts((prev) => {
                const existingIds = new Set(prev.map((a) => a.id));
                const fresh = msg.triggered_alerts.filter((a) => !existingIds.has(a.id));
                return [...fresh, ...prev].slice(0, 150);
              });
              if (audioEnabledRef.current) {
                const hasCrit = msg.triggered_alerts.some((a) => a.severity === "critical");
                playAlertChime(hasCrit ? "critical" : "warning");
              }
            }
          } else if (msg.type === "bed_updated") {
            if (msg.bed) upsertBed(msg.bed);
          } else if (msg.type === "bed_deleted") {
            setBeds((prev) => prev.filter((b) => b.bed_id !== msg.bed_id));
          } else if (msg.type === "alert_acknowledged") {
            if (msg.alert) {
              setAlerts((prev) => prev.map((a) => (a.id === msg.alert.id ? msg.alert : a)));
            }
            if (msg.bed) upsertBed(msg.bed);
          } else if (msg.type === "settings_updated" && msg.settings) {
            setSettings(msg.settings);
          }
        } catch {
          // ignore malformed messages
        }
      };

      ws.onclose = () => {
        setWsConnected(false);
        if (heartbeatTimer) window.clearInterval(heartbeatTimer);
        scheduleReconnect();
      };

      ws.onerror = () => {
        ws?.close();
      };
    };

    const scheduleReconnect = () => {
      if (unmounted) return;
      attempt += 1;
      const delay = Math.min(10000, 1000 * Math.pow(1.5, Math.min(attempt, 6)));
      reconnectTimer = window.setTimeout(connect, delay);
    };

    connect();

    return () => {
      unmounted = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (heartbeatTimer) window.clearInterval(heartbeatTimer);
      if (ws) ws.close();
    };
  }, [loadInitialData, upsertBed]);

  // Derived ward metrics
  const activeAlerts = alerts.filter((a) => !a.acknowledged);
  const criticalAlerts = activeAlerts.filter((a) => a.severity === "critical");
  const activeInfusionsCount = beds.filter((b) => b.desired_status === "Active").length;
  const lowBagCount = beds.filter(
    (b) =>
      b.remaining_volume_ml <= (settings?.low_bag_warning_ml ?? 50) ||
      b.remaining_percent <= (settings?.low_bag_warning_pct ?? 10)
  ).length;

  // Handlers
  async function handleSaveBed(payload, existingBed) {
    if (existingBed) {
      const updated = await api.updateBed(existingBed.id, payload);
      upsertBed(updated);
    } else {
      const created = await api.createBed(payload);
      upsertBed(created);
    }
  }

  async function handleDeleteBed(bed) {
    await api.deleteBed(bed.id);
    setBeds((prev) => prev.filter((b) => b.id !== bed.id));
  }

  async function handleTogglePause(bed) {
    setBusyBedId(bed.id);
    try {
      const nextStatus = bed.desired_status === "Active" ? "Paused" : "Active";
      const updated = await api.updateBed(bed.id, { status: nextStatus });
      upsertBed(updated);
    } finally {
      setBusyBedId(null);
    }
  }

  async function handleRefillBag(bed) {
    setBusyBedId(bed.id);
    try {
      const updated = await api.updateBed(bed.id, { refill_bag: true, status: "Active" });
      upsertBed(updated);
      const freshAlerts = await api.getAlerts({ limit: 100 });
      setAlerts(freshAlerts);
    } finally {
      setBusyBedId(null);
    }
  }

  async function handleAcknowledgeAlert(alertId) {
    const updatedAlert = await api.acknowledgeAlert(alertId);
    setAlerts((prev) => prev.map((a) => (a.id === updatedAlert.id ? updatedAlert : a)));
    const freshBeds = await api.getBeds();
    setBeds(freshBeds);
  }

  async function handleAcknowledgeAll() {
    await api.acknowledgeAllAlerts();
    await loadInitialData();
  }

  async function handleSaveSettings(payload) {
    const updated = await api.updateSettings(payload);
    setSettings(updated);
  }

  function openNewInfusionModal(prefill = null) {
    setEditingBed(null);
    setModalPrefill(prefill);
    setModalOpen(true);
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      {/* Top Clinical Navigation Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur-xs">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          {/* Brand */}
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-sky-600 to-blue-700 text-white shadow-sm">
              <Droplets className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-lg font-extrabold tracking-tight text-slate-900">FlowSight</h1>
                <span className="rounded-md bg-sky-100 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-sky-800">
                  ICU Station
                </span>
              </div>
              <p className="text-xs text-slate-500">Smart IV Drip Monitoring & Prediction</p>
            </div>
          </div>

          {/* Navigation Tabs */}
          <nav className="flex items-center gap-1 rounded-xl bg-slate-100 p-1">
            {[
              { id: "dashboard", label: "Ward Monitor", icon: Activity },
              { id: "calculator", label: "Drip Calculator", icon: Calculator },
              {
                id: "history",
                label: "History & Settings",
                icon: History,
                badge: activeAlerts.length > 0 ? activeAlerts.length : null,
              },
            ].map((tab) => {
              const Icon = tab.icon;
              const isActive = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                    isActive
                      ? "bg-white text-sky-700 shadow-xs"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span>{tab.label}</span>
                  {tab.badge && (
                    <span className="rounded-full bg-red-600 px-1.5 py-0.2 text-[10px] font-bold text-white">
                      {tab.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          {/* Right Controls */}
          <div className="flex items-center gap-2">
            {/* WebSocket Status Badge */}
            <div
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold ${
                wsConnected
                  ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                  : "border-amber-200 bg-amber-50 text-amber-700"
              }`}
              title={wsConnected ? "Live WebSocket telemetry active" : "Reconnecting to backend..."}
            >
              {wsConnected ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />}
              <span className="hidden sm:inline">{wsConnected ? "Live WS" : "Reconnecting"}</span>
            </div>

            {/* Audio Alert Chime Toggle */}
            <button
              type="button"
              onClick={() => {
                const next = !audioEnabled;
                setAudioEnabled(next);
                if (next) playAlertChime("warning");
              }}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-xs font-semibold transition ${
                audioEnabled
                  ? "border-sky-200 bg-sky-50 text-sky-700 hover:bg-sky-100"
                  : "border-slate-200 bg-white text-slate-500 hover:bg-slate-50"
              }`}
              title="Toggle audible safety alert chime"
            >
              {audioEnabled ? <Bell className="h-3.5 w-3.5" /> : <BellOff className="h-3.5 w-3.5" />}
              <span className="hidden md:inline">{audioEnabled ? "Chime On" : "Muted"}</span>
            </button>

            <button
              type="button"
              onClick={() => openNewInfusionModal()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-sky-600 px-3.5 py-2 text-xs font-bold text-white shadow-xs transition hover:bg-sky-700"
            >
              <Plus className="h-4 w-4" />
              New Infusion
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        {error && (
          <div className="mb-5 flex items-center justify-between gap-3 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-red-800">
            <span>{error}</span>
            <button
              type="button"
              onClick={loadInitialData}
              className="inline-flex items-center gap-1 rounded-lg bg-red-600 px-2.5 py-1 text-white hover:bg-red-700"
            >
              <RefreshCw className="h-3 w-3" />
              Retry
            </button>
          </div>
        )}

        {/* Active Safety Alert Banner */}
        {activeAlerts.length > 0 && (
          <div className="mb-6 overflow-hidden rounded-2xl border border-red-300 bg-red-50 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2 bg-red-600 px-4 py-2.5 text-white">
              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide">
                <ShieldAlert className="h-4 w-4 animate-pulse" />
                <span>
                  {activeAlerts.length} Active Safety Alert{activeAlerts.length > 1 ? "s" : ""}
                  {criticalAlerts.length > 0 ? ` (${criticalAlerts.length} Critical)` : ""}
                </span>
              </div>
              <button
                type="button"
                onClick={handleAcknowledgeAll}
                className="inline-flex items-center gap-1 rounded-lg bg-white/20 px-2.5 py-1 text-xs font-semibold text-white transition hover:bg-white/30"
              >
                <CheckCheck className="h-3.5 w-3.5" />
                Acknowledge All
              </button>
            </div>

            <div className="divide-y divide-red-200/70">
              {activeAlerts.slice(0, 4).map((alert) => (
                <div
                  key={alert.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-xs"
                >
                  <div className="flex items-center gap-2.5">
                    <AlertTriangle
                      className={`h-4 w-4 shrink-0 ${
                        alert.severity === "critical" ? "text-red-600" : "text-amber-600"
                      }`}
                    />
                    <span className="rounded-md bg-white px-2 py-0.5 font-bold text-slate-900 border border-red-200">
                      {alert.bed_id}
                    </span>
                    <span className="font-semibold text-slate-900">{alert.patient_name}</span>
                    <span className="text-slate-700">&mdash; {alert.message}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleAcknowledgeAlert(alert.id)}
                    className="inline-flex items-center gap-1 rounded-lg bg-red-600 px-3 py-1 text-xs font-semibold text-white hover:bg-red-700"
                  >
                    <Check className="h-3.5 w-3.5" />
                    Acknowledge
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* TAB 1: WARD MONITOR */}
        {activeTab === "dashboard" && (
          <>
            {/* KPI Summary Row */}
            <section className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
              <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="text-xs font-semibold text-slate-500">Monitored Beds</div>
                <div className="mt-1 tabular-nums text-2xl font-extrabold text-slate-900">
                  {beds.length}
                </div>
                <div className="mt-0.5 text-[11px] text-slate-500">
                  {activeInfusionsCount} active infusions
                </div>
              </div>

              <div
                className={`rounded-2xl border p-4 shadow-xs ${
                  activeAlerts.length > 0
                    ? "border-red-200 bg-red-50/70"
                    : "border-slate-200 bg-white"
                }`}
              >
                <div className="text-xs font-semibold text-slate-500">Active Alerts</div>
                <div
                  className={`mt-1 tabular-nums text-2xl font-extrabold ${
                    activeAlerts.length > 0 ? "text-red-600" : "text-emerald-600"
                  }`}
                >
                  {activeAlerts.length}
                </div>
                <div className="mt-0.5 text-[11px] text-slate-500">
                  {criticalAlerts.length > 0
                    ? `${criticalAlerts.length} critical require immediate check`
                    : "All ward infusions nominal"}
                </div>
              </div>

              <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="text-xs font-semibold text-slate-500">Low Bag Watch</div>
                <div
                  className={`mt-1 tabular-nums text-2xl font-extrabold ${
                    lowBagCount > 0 ? "text-amber-600" : "text-slate-900"
                  }`}
                >
                  {lowBagCount}
                </div>
                <div className="mt-0.5 text-[11px] text-slate-500">
                  &le; {settings?.low_bag_warning_ml ?? 50} mL or &le;{" "}
                  {settings?.low_bag_warning_pct ?? 10}% remaining
                </div>
              </div>

              <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="text-xs font-semibold text-slate-500">Occlusion Guard</div>
                <div className="mt-1 tabular-nums text-2xl font-extrabold text-sky-700">
                  {settings?.occlusion_timeout_sec ?? 5}s
                </div>
                <div className="mt-0.5 text-[11px] text-slate-500">
                  &plusmn;{settings?.flow_deviation_pct ?? 15}% rate tolerance active
                </div>
              </div>
            </section>

            {/* Bed Grid */}
            {loading ? (
              <div className="rounded-2xl border border-slate-200 bg-white py-16 text-center text-sm text-slate-500">
                Connecting to FlowSight telemetry stream...
              </div>
            ) : beds.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-300 bg-white py-16 text-center">
                <p className="text-sm font-semibold text-slate-700">No patient beds configured yet.</p>
                <button
                  type="button"
                  onClick={() => openNewInfusionModal()}
                  className="mt-3 inline-flex items-center gap-1.5 rounded-xl bg-sky-600 px-4 py-2 text-xs font-bold text-white hover:bg-sky-700"
                >
                  <Plus className="h-4 w-4" />
                  Add First Infusion
                </button>
              </div>
            ) : (
              <section className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-2">
                {beds.map((bed) => (
                  <BedCard
                    key={bed.id}
                    bed={bed}
                    settings={settings}
                    busy={busyBedId === bed.id}
                    onTogglePause={handleTogglePause}
                    onRefill={handleRefillBag}
                    onEdit={(b) => {
                      setEditingBed(b);
                      setModalPrefill(null);
                      setModalOpen(true);
                    }}
                    onAcknowledgeAlert={handleAcknowledgeAlert}
                  />
                ))}
              </section>
            )}
          </>
        )}

        {/* TAB 2: DRIP CALCULATOR */}
        {activeTab === "calculator" && (
          <DripCalculator
            onApplyToNewBed={(prefill) => {
              setActiveTab("dashboard");
              openNewInfusionModal(prefill);
            }}
          />
        )}

        {/* TAB 3: HISTORY & SETTINGS */}
        {activeTab === "history" && (
          <HistorySettings
            alerts={alerts}
            settings={settings}
            onAcknowledgeAlert={handleAcknowledgeAlert}
            onAcknowledgeAll={handleAcknowledgeAll}
            onSaveSettings={handleSaveSettings}
          />
        )}
      </main>

      {/* Add / Edit Infusion Modal */}
      <InfusionModal
        open={modalOpen}
        initialBed={editingBed}
        prefill={modalPrefill}
        onClose={() => setModalOpen(false)}
        onSave={handleSaveBed}
        onDelete={handleDeleteBed}
      />
    </div>
  );
}
