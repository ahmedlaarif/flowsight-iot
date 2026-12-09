import React from "react";
import {
  Activity,
  AlertTriangle,
  Check,
  Clock,
  Droplets,
  Edit3,
  Pause,
  Play,
  RotateCcw,
  Radio,
} from "lucide-react";
import { IvBagVisual } from "./IvBagVisual";
import { Sparkline } from "./Sparkline";

const STATUS_STYLES = {
  Active: {
    badge: "bg-emerald-50 text-emerald-700 border-emerald-200",
    dot: "bg-emerald-500",
  },
  Alert: {
    badge: "bg-red-50 text-red-700 border-red-200",
    dot: "bg-red-500 animate-ping",
  },
  Paused: {
    badge: "bg-amber-50 text-amber-700 border-amber-200",
    dot: "bg-amber-500",
  },
  Idle: {
    badge: "bg-slate-100 text-slate-600 border-slate-200",
    dot: "bg-slate-400",
  },
};

const ALERT_LABELS = {
  OCCLUSION: "Tube Occlusion",
  EMPTY_BAG: "Empty Bag (Critical)",
  LOW_BAG: "Low Bag",
  OVERDOSE: "Fast Flow (Overdose)",
  UNDERDOSE: "Slow Flow (Underdose)",
};

export function BedCard({
  bed,
  settings,
  onTogglePause,
  onRefill,
  onEdit,
  onAcknowledgeAlert,
  busy = false,
}) {
  const statusStyle = STATUS_STYLES[bed.status] || STATUS_STYLES.Idle;
  const hasCritical = bed.active_alerts.some((a) => a.severity === "critical");
  const hasWarning = bed.active_alerts.some((a) => a.severity === "warning");

  const lowBagCritical = bed.remaining_volume_ml <= (settings?.critical_bag_ml ?? 15);
  const lowBagWarn =
    !lowBagCritical &&
    (bed.remaining_volume_ml <= (settings?.low_bag_warning_ml ?? 50) ||
      bed.remaining_percent <= (settings?.low_bag_warning_pct ?? 10));

  const deviationAbs = Math.abs(bed.flow_deviation_pct || 0);
  const deviationLimit = settings?.flow_deviation_pct ?? 15;
  const deviationBad = bed.status !== "Paused" && bed.status !== "Idle" && deviationAbs > deviationLimit;

  const progressBarColor = lowBagCritical || hasCritical
    ? "bg-red-500"
    : lowBagWarn || hasWarning
      ? "bg-amber-500"
      : bed.status === "Paused" || bed.status === "Idle"
        ? "bg-slate-400"
        : "bg-sky-600";

  return (
    <div
      className={`flex flex-col rounded-2xl border bg-white p-5 shadow-sm transition-all ${
        hasCritical
          ? "border-red-300 ring-2 ring-red-100 animate-alert-ring"
          : hasWarning
            ? "border-amber-300 ring-1 ring-amber-100"
            : "border-slate-200 hover:border-sky-300 hover:shadow-md"
      }`}
    >
      {/* Header Row */}
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center rounded-lg bg-sky-700 px-2.5 py-0.5 text-xs font-bold tracking-wide text-white">
              {bed.bed_id}
            </span>
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${statusStyle.badge}`}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${statusStyle.dot}`} />
              {bed.status}
            </span>
            <span
              className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600"
              title={`Device: ${bed.device_id || "Unassigned"} (${bed.sensor_mode} sensor mode)`}
            >
              <Radio className="h-3 w-3 text-sky-600" />
              {bed.sensor_mode === "dual"
                ? "Dual Sensor"
                : bed.sensor_mode === "optical"
                  ? "IR Optical"
                  : "Load Cell"}
            </span>
          </div>
          <h3 className="mt-2 truncate text-base font-bold text-slate-900">
            {bed.patient_name}
          </h3>
          <p className="truncate text-xs text-slate-500">
            {bed.medication} &middot; {bed.drop_factor} gtt/mL
          </p>
        </div>

        <button
          type="button"
          onClick={() => onEdit(bed)}
          className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-sky-700"
          title="Configure infusion"
        >
          <Edit3 className="h-4 w-4" />
        </button>
      </div>

      {/* Active Alerts on Bed */}
      {bed.active_alerts.length > 0 && (
        <div className="mt-3 space-y-1.5">
          {bed.active_alerts.map((alert) => (
            <div
              key={alert.id}
              className={`flex items-center justify-between gap-2 rounded-xl border px-3 py-2 text-xs ${
                alert.severity === "critical"
                  ? "border-red-200 bg-red-50 text-red-800"
                  : "border-amber-200 bg-amber-50 text-amber-900"
              }`}
            >
              <div className="flex items-start gap-2 min-w-0">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <div className="min-w-0">
                  <span className="font-bold">
                    {ALERT_LABELS[alert.alert_type] || alert.alert_type}:{" "}
                  </span>
                  <span className="break-words">{alert.message}</span>
                </div>
              </div>
              <button
                type="button"
                onClick={() => onAcknowledgeAlert(alert.id)}
                className={`inline-flex shrink-0 items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-semibold transition ${
                  alert.severity === "critical"
                    ? "bg-red-600 text-white hover:bg-red-700"
                    : "bg-amber-600 text-white hover:bg-amber-700"
                }`}
              >
                <Check className="h-3 w-3" />
                Ack
              </button>
            </div>
          ))}
        </div>
      )}

      {/* Main Clinical Telemetry Body */}
      <div className="mt-4 flex items-center gap-4">
        <IvBagVisual
          percent={bed.remaining_percent}
          status={bed.status}
          critical={lowBagCritical}
          warning={lowBagWarn}
        />

        <div className="min-w-0 flex-1 space-y-2.5">
          {/* Volume & Progress */}
          <div>
            <div className="flex items-baseline justify-between text-xs">
              <span className="font-medium text-slate-500">Remaining Volume</span>
              <span className="tabular-nums font-bold text-slate-900">
                {bed.remaining_volume_ml.toFixed(1)}{" "}
                <span className="font-normal text-slate-500">/ {bed.bag_volume_ml.toFixed(0)} mL</span>
              </span>
            </div>
            <div className="mt-1.5 h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className={`h-full rounded-full transition-all duration-500 ${progressBarColor}`}
                style={{ width: `${Math.max(0, Math.min(100, bed.remaining_percent))}%` }}
              />
            </div>
            <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500 tabular-nums">
              <span>{bed.remaining_percent.toFixed(1)}% full</span>
              <span>Device: {bed.device_id || "—"}</span>
            </div>
          </div>

          {/* Flow Rate & ETA Grid */}
          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-xl bg-slate-50 p-2.5 border border-slate-100">
              <div className="flex items-center gap-1 text-[11px] font-medium text-slate-500">
                <Droplets className="h-3 w-3 text-sky-600" />
                Flow Rate
              </div>
              <div className="mt-0.5 tabular-nums text-base font-bold text-slate-900">
                {bed.smoothed_rate_ml_hr.toFixed(1)}{" "}
                <span className="text-xs font-medium text-slate-500">mL/hr</span>
              </div>
              <div className="tabular-nums text-[11px] text-slate-500">
                {bed.current_drops_per_min.toFixed(1)} gtt/min
              </div>
            </div>

            <div className="rounded-xl bg-slate-50 p-2.5 border border-slate-100">
              <div className="flex items-center gap-1 text-[11px] font-medium text-slate-500">
                <Clock className="h-3 w-3 text-sky-600" />
                Predicted ETA
              </div>
              <div
                className={`mt-0.5 tabular-nums text-base font-bold ${
                  lowBagCritical ? "text-red-600" : "text-sky-700"
                }`}
              >
                {bed.eta_formatted}
              </div>
              <div className="tabular-nums text-[11px] text-slate-500">
                Target {bed.target_rate_ml_hr.toFixed(0)} mL/hr
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Sparkline & Target Deviation */}
      <div className="mt-3 rounded-xl border border-slate-100 bg-slate-50/70 px-3 py-2">
        <div className="mb-1 flex items-center justify-between text-[11px]">
          <span className="inline-flex items-center gap-1 font-medium text-slate-500">
            <Activity className="h-3 w-3 text-sky-600" />
            Live Flow Trend
          </span>
          <span
            className={`tabular-nums font-semibold ${
              deviationBad ? "text-red-600" : "text-slate-600"
            }`}
          >
            {bed.flow_deviation_pct > 0 ? `+${bed.flow_deviation_pct}%` : `${bed.flow_deviation_pct}%`} vs target
          </span>
        </div>
        <Sparkline
          rates={bed.recent_rates}
          target={bed.target_rate_ml_hr}
          isAlert={hasCritical || deviationBad}
        />
      </div>

      {/* Action Buttons */}
      <div className="mt-4 flex items-center gap-2 border-t border-slate-100 pt-3">
        <button
          type="button"
          disabled={busy}
          onClick={() => onTogglePause(bed)}
          className={`flex flex-1 items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold transition disabled:opacity-50 ${
            bed.desired_status === "Active"
              ? "bg-slate-100 text-slate-700 hover:bg-amber-100 hover:text-amber-800"
              : "bg-sky-600 text-white hover:bg-sky-700"
          }`}
        >
          {bed.desired_status === "Active" ? (
            <>
              <Pause className="h-3.5 w-3.5" />
              Pause
            </>
          ) : (
            <>
              <Play className="h-3.5 w-3.5" />
              Resume
            </>
          )}
        </button>

        <button
          type="button"
          disabled={busy}
          onClick={() => onRefill(bed)}
          className="flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-sky-200 bg-sky-50 px-3 py-2 text-xs font-semibold text-sky-700 transition hover:bg-sky-100 disabled:opacity-50"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          New Bag
        </button>
      </div>
    </div>
  );
}
