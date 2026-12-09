import React, { useEffect, useState } from "react";
import { Check, CheckCheck, History, Save, Sliders } from "lucide-react";

export function HistorySettings({
  alerts,
  settings,
  onAcknowledgeAlert,
  onAcknowledgeAll,
  onSaveSettings,
}) {
  const [filter, setFilter] = useState("all"); // all | active | critical | warning
  const [form, setForm] = useState({
    occlusion_timeout_sec: 5,
    low_bag_warning_ml: 50,
    low_bag_warning_pct: 10,
    critical_bag_ml: 15,
    flow_deviation_pct: 15,
    ema_alpha: 0.35,
  });
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState("");

  useEffect(() => {
    if (settings) {
      setForm({
        occlusion_timeout_sec: settings.occlusion_timeout_sec,
        low_bag_warning_ml: settings.low_bag_warning_ml,
        low_bag_warning_pct: settings.low_bag_warning_pct,
        critical_bag_ml: settings.critical_bag_ml,
        flow_deviation_pct: settings.flow_deviation_pct,
        ema_alpha: settings.ema_alpha,
      });
    }
  }, [settings]);

  const filteredAlerts = alerts.filter((a) => {
    if (filter === "active") return !a.acknowledged;
    if (filter === "critical") return a.severity === "critical";
    if (filter === "warning") return a.severity === "warning";
    return true;
  });

  const activeCount = alerts.filter((a) => !a.acknowledged).length;

  async function handleSave(e) {
    e.preventDefault();
    setSaving(true);
    setSavedMsg("");
    try {
      await onSaveSettings({
        occlusion_timeout_sec: Number(form.occlusion_timeout_sec),
        low_bag_warning_ml: Number(form.low_bag_warning_ml),
        low_bag_warning_pct: Number(form.low_bag_warning_pct),
        critical_bag_ml: Number(form.critical_bag_ml),
        flow_deviation_pct: Number(form.flow_deviation_pct),
        ema_alpha: Number(form.ema_alpha),
      });
      setSavedMsg("Safety thresholds saved.");
      setTimeout(() => setSavedMsg(""), 3000);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      {/* Alert History Log */}
      <div className="lg:col-span-8 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-sky-100 text-sky-700">
              <History className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-slate-900">Safety Alert & Event Log</h2>
              <p className="text-xs text-slate-500">
                Timestamped audit trail of occlusion, bag level, and flow rate alerts.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-xl bg-slate-100 p-1 text-xs font-semibold">
              {[
                { id: "all", label: "All" },
                { id: "active", label: `Active (${activeCount})` },
                { id: "critical", label: "Critical" },
                { id: "warning", label: "Warning" },
              ].map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setFilter(tab.id)}
                  className={`rounded-lg px-2.5 py-1 transition ${
                    filter === tab.id ? "bg-white text-sky-700 shadow-xs" : "text-slate-600"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            {activeCount > 0 && (
              <button
                type="button"
                onClick={onAcknowledgeAll}
                className="inline-flex items-center gap-1.5 rounded-xl bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-700"
              >
                <CheckCheck className="h-3.5 w-3.5" />
                Ack All
              </button>
            )}
          </div>
        </div>

        <div className="mt-4 overflow-x-auto">
          {filteredAlerts.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 py-12 text-center text-sm text-slate-500">
              No alerts match the selected filter.
            </div>
          ) : (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-100 text-[11px] uppercase tracking-wide text-slate-500">
                  <th className="py-2.5 pr-3">Time</th>
                  <th className="py-2.5 pr-3">Bed / Patient</th>
                  <th className="py-2.5 pr-3">Alert</th>
                  <th className="py-2.5 pr-3">Details</th>
                  <th className="py-2.5 text-right">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredAlerts.map((alert) => (
                  <tr key={alert.id} className="hover:bg-slate-50/70">
                    <td className="whitespace-nowrap py-3 pr-3 tabular-nums text-slate-500">
                      {new Date(alert.created_at).toLocaleTimeString([], {
                        hour: "2-digit",
                        minute: "2-digit",
                        second: "2-digit",
                      })}
                    </td>
                    <td className="py-3 pr-3">
                      <div className="font-bold text-slate-900">{alert.bed_id}</div>
                      <div className="text-[11px] text-slate-500">{alert.patient_name}</div>
                    </td>
                    <td className="whitespace-nowrap py-3 pr-3">
                      <span
                        className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-bold ${
                          alert.severity === "critical"
                            ? "bg-red-100 text-red-700"
                            : "bg-amber-100 text-amber-800"
                        }`}
                      >
                        {alert.alert_type}
                      </span>
                    </td>
                    <td className="max-w-xs py-3 pr-3 text-slate-700">{alert.message}</td>
                    <td className="whitespace-nowrap py-3 text-right">
                      {alert.acknowledged ? (
                        <span className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 px-2 py-1 text-[11px] font-semibold text-emerald-700">
                          <Check className="h-3 w-3" />
                          Ack ({alert.acknowledged_by || "Nurse"})
                        </span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => onAcknowledgeAlert(alert.id)}
                          className="rounded-lg bg-red-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-red-700"
                        >
                          Acknowledge
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {/* Threshold Settings Panel */}
      <div className="lg:col-span-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-sky-100 text-sky-700">
            <Sliders className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-bold text-slate-900">Safety Alert Thresholds</h2>
            <p className="text-xs text-slate-500">Clinical trigger limits applied ward-wide.</p>
          </div>
        </div>

        <form onSubmit={handleSave} className="mt-5 space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Occlusion No-Flow Timeout (seconds)
            </label>
            <input
              type="number"
              min="2"
              max="120"
              value={form.occlusion_timeout_sec}
              onChange={(e) => setForm({ ...form, occlusion_timeout_sec: e.target.value })}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm font-semibold tabular-nums focus:border-sky-500 focus:outline-none"
            />
            <p className="mt-1 text-[11px] text-slate-500">Default: 5 seconds without drops or weight change.</p>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700">
                Low Bag Warning (mL)
              </label>
              <input
                type="number"
                min="1"
                max="1000"
                value={form.low_bag_warning_ml}
                onChange={(e) => setForm({ ...form, low_bag_warning_ml: e.target.value })}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm font-semibold tabular-nums focus:border-sky-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700">
                Low Bag Warning (%)
              </label>
              <input
                type="number"
                min="1"
                max="50"
                value={form.low_bag_warning_pct}
                onChange={(e) => setForm({ ...form, low_bag_warning_pct: e.target.value })}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm font-semibold tabular-nums focus:border-sky-500 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Critical Empty Bag Alert (mL)
            </label>
            <input
              type="number"
              min="0"
              max="500"
              value={form.critical_bag_ml}
              onChange={(e) => setForm({ ...form, critical_bag_ml: e.target.value })}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm font-semibold tabular-nums focus:border-sky-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Flow Rate Deviation Tolerance (&plusmn;%)
            </label>
            <input
              type="number"
              min="1"
              max="100"
              value={form.flow_deviation_pct}
              onChange={(e) => setForm({ ...form, flow_deviation_pct: e.target.value })}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm font-semibold tabular-nums focus:border-sky-500 focus:outline-none"
            />
            <p className="mt-1 text-[11px] text-slate-500">
              Triggers Overdose / Underdose alert outside &plusmn;{form.flow_deviation_pct}%.
            </p>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Flow Smoothing Factor (EMA &alpha;)
            </label>
            <input
              type="number"
              min="0.05"
              max="1"
              step="0.05"
              value={form.ema_alpha}
              onChange={(e) => setForm({ ...form, ema_alpha: e.target.value })}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm font-semibold tabular-nums focus:border-sky-500 focus:outline-none"
            />
          </div>

          {savedMsg && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-700">
              {savedMsg}
            </div>
          )}

          <button
            type="submit"
            disabled={saving}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-sky-600 px-4 py-2.5 text-xs font-bold text-white shadow-xs transition hover:bg-sky-700 disabled:opacity-50"
          >
            <Save className="h-4 w-4" />
            {saving ? "Saving..." : "Save Safety Thresholds"}
          </button>
        </form>
      </div>
    </div>
  );
}
