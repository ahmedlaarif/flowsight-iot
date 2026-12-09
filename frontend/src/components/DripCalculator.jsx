import React, { useState } from "react";
import { ArrowRight, Calculator, Droplets } from "lucide-react";

const DROP_FACTOR_PRESETS = [
  { value: 10, label: "10 gtt/mL", desc: "Blood / Macro" },
  { value: 15, label: "15 gtt/mL", desc: "Macro-drip" },
  { value: 20, label: "20 gtt/mL", desc: "Standard" },
  { value: 60, label: "60 gtt/mL", desc: "Micro-drip" },
];

export function DripCalculator({ onApplyToNewBed }) {
  const [mode, setMode] = useState("duration"); // duration | rate
  const [volumeMl, setVolumeMl] = useState(500);
  const [hours, setHours] = useState(4);
  const [minutes, setMinutes] = useState(0);
  const [rateMlHr, setRateMlHr] = useState(125);
  const [dropFactor, setDropFactor] = useState(20);

  const vol = Math.max(0, Number(volumeMl) || 0);
  const df = Math.max(1, Number(dropFactor) || 20);

  const totalMinutes =
    mode === "duration"
      ? Math.max(0, (Number(hours) || 0) * 60 + (Number(minutes) || 0))
      : Number(rateMlHr) > 0
        ? (vol / Number(rateMlHr)) * 60
        : 0;

  const computedRateMlHr =
    mode === "rate"
      ? Math.max(0, Number(rateMlHr) || 0)
      : totalMinutes > 0
        ? (vol / totalMinutes) * 60
        : 0;

  // Clinical formula: drops_per_min = (volume_ml * drop_factor) / time_minutes
  const dropsPerMin = totalMinutes > 0 ? (vol * df) / totalMinutes : 0;
  const secondsPerDrop = dropsPerMin > 0 ? 60 / dropsPerMin : 0;

  const fmtHours = Math.floor(totalMinutes / 60);
  const fmtMins = Math.round(totalMinutes % 60);
  const durationLabel = totalMinutes > 0 ? `${fmtHours}h ${String(fmtMins).padStart(2, "0")}m` : "--";

  // Clamp animation cycle so very fast or slow drips still animate cleanly
  const animDurationSec =
    secondsPerDrop > 0 ? Math.max(0.35, Math.min(4.5, secondsPerDrop)) : 0;

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      {/* Input Panel */}
      <div className="lg:col-span-7 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-sky-100 text-sky-700">
              <Calculator className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-lg font-bold text-slate-900">Clinical IV Drip Rate Calculator</h2>
              <p className="text-xs text-slate-500">
                Formula: <code className="rounded bg-slate-100 px-1.5 py-0.5 text-sky-800">drops/min = (volume_ml &times; drop_factor) / time_minutes</code>
              </p>
            </div>
          </div>

          <div className="inline-flex rounded-xl bg-slate-100 p-1 text-xs font-semibold">
            <button
              type="button"
              onClick={() => setMode("duration")}
              className={`rounded-lg px-3 py-1.5 transition ${
                mode === "duration" ? "bg-white text-sky-700 shadow-xs" : "text-slate-600"
              }`}
            >
              From Duration
            </button>
            <button
              type="button"
              onClick={() => setMode("rate")}
              className={`rounded-lg px-3 py-1.5 transition ${
                mode === "rate" ? "bg-white text-sky-700 shadow-xs" : "text-slate-600"
              }`}
            >
              From mL/hr
            </button>
          </div>
        </div>

        <div className="mt-6 space-y-5">
          {/* Volume */}
          <div>
            <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
              Infusion Bag Volume (mL)
            </label>
            <div className="mt-1.5 flex flex-wrap items-center gap-3">
              <input
                type="number"
                min="1"
                max="5000"
                value={volumeMl}
                onChange={(e) => setVolumeMl(e.target.value)}
                className="w-36 rounded-xl border border-slate-200 px-3.5 py-2.5 text-base font-bold text-slate-900 tabular-nums focus:border-sky-500 focus:outline-none"
              />
              <div className="flex flex-wrap gap-1.5">
                {[100, 250, 500, 1000].map((v) => (
                  <button
                    key={v}
                    type="button"
                    onClick={() => setVolumeMl(v)}
                    className={`rounded-xl px-3 py-2 text-xs font-semibold transition ${
                      Number(volumeMl) === v
                        ? "bg-sky-600 text-white"
                        : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                    }`}
                  >
                    {v} mL
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Duration or Target Rate */}
          {mode === "duration" ? (
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
                Prescribed Infusion Duration
              </label>
              <div className="mt-1.5 grid grid-cols-2 gap-3 max-w-sm">
                <div className="relative">
                  <input
                    type="number"
                    min="0"
                    max="96"
                    value={hours}
                    onChange={(e) => setHours(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 pr-12 text-base font-bold text-slate-900 tabular-nums focus:border-sky-500 focus:outline-none"
                  />
                  <span className="pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-xs font-semibold text-slate-400">
                    hrs
                  </span>
                </div>
                <div className="relative">
                  <input
                    type="number"
                    min="0"
                    max="59"
                    value={minutes}
                    onChange={(e) => setMinutes(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 pr-12 text-base font-bold text-slate-900 tabular-nums focus:border-sky-500 focus:outline-none"
                  />
                  <span className="pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-xs font-semibold text-slate-400">
                    min
                  </span>
                </div>
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {[
                  { label: "30 min", h: 0, m: 30 },
                  { label: "1 hr", h: 1, m: 0 },
                  { label: "2 hrs", h: 2, m: 0 },
                  { label: "4 hrs", h: 4, m: 0 },
                  { label: "8 hrs", h: 8, m: 0 },
                ].map((preset) => (
                  <button
                    key={preset.label}
                    type="button"
                    onClick={() => {
                      setHours(preset.h);
                      setMinutes(preset.m);
                    }}
                    className="rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600 hover:bg-sky-50 hover:text-sky-700"
                  >
                    {preset.label}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
                Prescribed Flow Rate (mL/hr)
              </label>
              <div className="mt-1.5 flex items-center gap-3">
                <input
                  type="number"
                  min="1"
                  max="2000"
                  value={rateMlHr}
                  onChange={(e) => setRateMlHr(e.target.value)}
                  className="w-40 rounded-xl border border-slate-200 px-3.5 py-2.5 text-base font-bold text-slate-900 tabular-nums focus:border-sky-500 focus:outline-none"
                />
                <span className="text-xs font-medium text-slate-500">mL per hour</span>
              </div>
            </div>
          )}

          {/* Drop Factor */}
          <div>
            <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
              IV Tubing Drop Factor
            </label>
            <div className="mt-1.5 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              {DROP_FACTOR_PRESETS.map((preset) => (
                <button
                  key={preset.value}
                  type="button"
                  onClick={() => setDropFactor(preset.value)}
                  className={`rounded-xl border p-3 text-left transition ${
                    Number(dropFactor) === preset.value
                      ? "border-sky-600 bg-sky-50 ring-1 ring-sky-200"
                      : "border-slate-200 bg-white hover:bg-slate-50"
                  }`}
                >
                  <div className="text-sm font-bold text-slate-900">{preset.label}</div>
                  <div className="text-[11px] text-slate-500">{preset.desc}</div>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Live Output + Drip Chamber Preview */}
      <div className="lg:col-span-5 flex flex-col justify-between rounded-2xl border border-sky-200 bg-gradient-to-br from-sky-700 via-sky-800 to-blue-900 p-6 text-white shadow-md">
        <div>
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-sky-200">
              Calculated Infusion Prescription
            </span>
            <Droplets className="h-5 w-5 text-sky-300" />
          </div>

          <div className="mt-5 flex items-center gap-6">
            {/* Live Drip Chamber Visualization */}
            <div className="relative flex h-28 w-16 shrink-0 flex-col items-center rounded-2xl border-2 border-sky-300/50 bg-sky-950/50 py-2">
              <div className="h-2.5 w-3 rounded-b-full bg-sky-300" />
              {animDurationSec > 0 && (
                <div
                  className="animate-drip h-3 w-2.5 rounded-full bg-sky-300 shadow-[0_0_8px_rgba(125,211,252,0.85)]"
                  style={{ animationDuration: `${animDurationSec}s` }}
                />
              )}
              <div className="mt-auto h-5 w-full rounded-b-xl bg-sky-400/35" />
            </div>

            <div>
              <div className="text-xs font-medium text-sky-200">Target Drip Rate</div>
              <div className="tabular-nums text-4xl font-extrabold tracking-tight">
                {dropsPerMin.toFixed(1)}
                <span className="ml-1.5 text-base font-medium text-sky-200">gtt/min</span>
              </div>
              <div className="mt-1 text-xs text-sky-200 tabular-nums">
                {secondsPerDrop > 0
                  ? `1 drop every ${secondsPerDrop.toFixed(2)} seconds`
                  : "Enter volume and duration"}
              </div>
            </div>
          </div>

          <div className="mt-6 grid grid-cols-2 gap-3">
            <div className="rounded-xl bg-white/10 p-3.5 backdrop-blur-xs">
              <div className="text-[11px] font-medium text-sky-200">Volumetric Rate</div>
              <div className="mt-0.5 tabular-nums text-xl font-bold">
                {computedRateMlHr.toFixed(1)} <span className="text-xs font-normal">mL/hr</span>
              </div>
            </div>
            <div className="rounded-xl bg-white/10 p-3.5 backdrop-blur-xs">
              <div className="text-[11px] font-medium text-sky-200">Estimated Duration</div>
              <div className="mt-0.5 tabular-nums text-xl font-bold">{durationLabel}</div>
            </div>
            <div className="rounded-xl bg-white/10 p-3.5 backdrop-blur-xs">
              <div className="text-[11px] font-medium text-sky-200">Total Drops</div>
              <div className="mt-0.5 tabular-nums text-lg font-bold">
                {Math.round(vol * df).toLocaleString()}
              </div>
            </div>
            <div className="rounded-xl bg-white/10 p-3.5 backdrop-blur-xs">
              <div className="text-[11px] font-medium text-sky-200">Safe Tolerance (&plusmn;15%)</div>
              <div className="mt-0.5 tabular-nums text-sm font-bold">
                {(computedRateMlHr * 0.85).toFixed(0)} &ndash; {(computedRateMlHr * 1.15).toFixed(0)} mL/hr
              </div>
            </div>
          </div>
        </div>

        <button
          type="button"
          disabled={vol <= 0 || totalMinutes <= 0}
          onClick={() =>
            onApplyToNewBed({
              bag_volume_ml: vol,
              drop_factor: df,
              target_duration_min: Math.round(totalMinutes),
              target_rate_ml_hr: Number(computedRateMlHr.toFixed(1)),
              mode,
            })
          }
          className="mt-6 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-white px-4 py-3 text-sm font-bold text-sky-800 shadow-sm transition hover:bg-sky-50 disabled:opacity-50"
        >
          Apply to New Patient Infusion
          <ArrowRight className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
