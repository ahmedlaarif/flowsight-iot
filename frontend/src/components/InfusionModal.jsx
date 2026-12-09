import React, { useEffect, useState } from "react";
import { Trash2, X } from "lucide-react";

const DROP_FACTORS = [
  { value: 10, label: "10 (Macro)" },
  { value: 15, label: "15 (Macro)" },
  { value: 20, label: "20 (Standard)" },
  { value: 60, label: "60 (Micro-drip)" },
];

export function InfusionModal({ open, initialBed, prefill, onClose, onSave, onDelete }) {
  const isEdit = Boolean(initialBed);

  const [bedId, setBedId] = useState("");
  const [deviceId, setDeviceId] = useState("");
  const [patientName, setPatientName] = useState("");
  const [medication, setMedication] = useState("0.9% Normal Saline");
  const [bagVolumeMl, setBagVolumeMl] = useState(500);
  const [dropFactor, setDropFactor] = useState(20);
  const [prescriptionMode, setPrescriptionMode] = useState("duration"); // duration | rate
  const [targetDurationMin, setTargetDurationMin] = useState(240);
  const [targetRateMlHr, setTargetRateMlHr] = useState(125);
  const [status, setStatus] = useState("Active");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setError("");
    if (initialBed) {
      setBedId(initialBed.bed_id);
      setDeviceId(initialBed.device_id || "");
      setPatientName(initialBed.patient_name);
      setMedication(initialBed.medication);
      setBagVolumeMl(initialBed.bag_volume_ml);
      setDropFactor(initialBed.drop_factor);
      setTargetDurationMin(Math.round(initialBed.target_duration_min));
      setTargetRateMlHr(initialBed.target_rate_ml_hr);
      setStatus(initialBed.desired_status || "Active");
      setPrescriptionMode("rate");
    } else {
      setBedId(prefill?.bed_id || "ICU-05");
      setDeviceId(prefill?.device_id || "");
      setPatientName(prefill?.patient_name || "");
      setMedication(prefill?.medication || "0.9% Normal Saline");
      setBagVolumeMl(prefill?.bag_volume_ml ?? 500);
      setDropFactor(prefill?.drop_factor ?? 20);
      setTargetDurationMin(prefill?.target_duration_min ?? 240);
      setTargetRateMlHr(prefill?.target_rate_ml_hr ?? 125);
      setPrescriptionMode(prefill?.mode || "duration");
      setStatus("Active");
    }
  }, [open, initialBed, prefill]);

  if (!open) return null;

  // Live clinical formula preview
  const vol = Number(bagVolumeMl) || 0;
  const df = Number(dropFactor) || 20;
  const computedRate =
    prescriptionMode === "rate"
      ? Number(targetRateMlHr) || 0
      : Number(targetDurationMin) > 0
        ? (vol / Number(targetDurationMin)) * 60
        : 0;
  const computedDuration =
    prescriptionMode === "duration"
      ? Number(targetDurationMin) || 0
      : computedRate > 0
        ? (vol / computedRate) * 60
        : 0;
  const computedDropsPerMin = computedDuration > 0 ? (vol * df) / computedDuration : 0;

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    if (!patientName.trim()) {
      setError("Patient name is required.");
      return;
    }
    if (!isEdit && !bedId.trim()) {
      setError("Bed ID is required.");
      return;
    }

    const payload = {
      patient_name: patientName.trim(),
      medication: medication.trim() || "0.9% Normal Saline",
      device_id: deviceId.trim() || `ESP32-${bedId.trim().toUpperCase()}`,
      bag_volume_ml: Number(bagVolumeMl),
      drop_factor: Number(dropFactor),
      status,
      ...(prescriptionMode === "rate"
        ? { target_rate_ml_hr: Number(targetRateMlHr) }
        : { target_duration_min: Number(targetDurationMin) }),
    };

    if (!isEdit) {
      payload.bed_id = bedId.trim().toUpperCase();
    }

    setSaving(true);
    try {
      await onSave(payload, initialBed);
      onClose();
    } catch (err) {
      setError(err.message || "Failed to save infusion.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs">
      <div className="w-full max-w-xl overflow-hidden rounded-2xl bg-white shadow-2xl border border-slate-200">
        <div className="flex items-center justify-between border-b border-slate-100 bg-sky-50/70 px-6 py-4">
          <div>
            <h2 className="text-lg font-bold text-slate-900">
              {isEdit ? `Configure Infusion — ${initialBed.bed_id}` : "Add New IV Infusion"}
            </h2>
            <p className="text-xs text-slate-500">
              Assign patient, IV bag volume, drop factor, and prescribed target rate.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-500 hover:bg-white hover:text-slate-800"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 p-6">
          {error && (
            <div className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700">
              {error}
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Bed ID</label>
              <input
                type="text"
                value={bedId}
                disabled={isEdit}
                onChange={(e) => setBedId(e.target.value)}
                placeholder="e.g. ICU-05"
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-sky-500 focus:outline-none disabled:bg-slate-100 disabled:text-slate-500"
                required
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700">ESP32 Device ID</label>
              <input
                type="text"
                value={deviceId}
                onChange={(e) => setDeviceId(e.target.value)}
                placeholder={`ESP32-${bedId || "ICU-05"}`}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-sky-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700">Patient Name</label>
              <input
                type="text"
                value={patientName}
                onChange={(e) => setPatientName(e.target.value)}
                placeholder="Full patient name"
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-sky-500 focus:outline-none"
                required
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700">Medication / Fluid</label>
              <input
                type="text"
                value={medication}
                onChange={(e) => setMedication(e.target.value)}
                placeholder="0.9% Normal Saline"
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-sky-500 focus:outline-none"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Bag Volume (mL)</label>
              <input
                type="number"
                min="10"
                max="5000"
                step="10"
                value={bagVolumeMl}
                onChange={(e) => setBagVolumeMl(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-sky-500 focus:outline-none"
                required
              />
              <div className="mt-1.5 flex gap-1.5">
                {[100, 250, 500, 1000].map((v) => (
                  <button
                    key={v}
                    type="button"
                    onClick={() => setBagVolumeMl(v)}
                    className={`rounded-lg px-2 py-0.5 text-[11px] font-medium transition ${
                      Number(bagVolumeMl) === v
                        ? "bg-sky-600 text-white"
                        : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    {v} mL
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700">
                Drop Factor (gtt/mL)
              </label>
              <div className="mt-1 grid grid-cols-2 gap-1.5">
                {DROP_FACTORS.map((dfOption) => (
                  <button
                    key={dfOption.value}
                    type="button"
                    onClick={() => setDropFactor(dfOption.value)}
                    className={`rounded-xl border px-2.5 py-1.5 text-xs font-semibold transition ${
                      Number(dropFactor) === dfOption.value
                        ? "border-sky-600 bg-sky-50 text-sky-800"
                        : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                    }`}
                  >
                    {dfOption.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Target Rate vs Duration toggle */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-700">Prescribed Infusion Target</span>
              <div className="inline-flex rounded-lg bg-slate-200/80 p-0.5 text-xs font-semibold">
                <button
                  type="button"
                  onClick={() => setPrescriptionMode("duration")}
                  className={`rounded-md px-2.5 py-1 transition ${
                    prescriptionMode === "duration"
                      ? "bg-white text-sky-700 shadow-xs"
                      : "text-slate-600"
                  }`}
                >
                  By Duration (min)
                </button>
                <button
                  type="button"
                  onClick={() => setPrescriptionMode("rate")}
                  className={`rounded-md px-2.5 py-1 transition ${
                    prescriptionMode === "rate"
                      ? "bg-white text-sky-700 shadow-xs"
                      : "text-slate-600"
                  }`}
                >
                  By Rate (mL/hr)
                </button>
              </div>
            </div>

            <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
              {prescriptionMode === "duration" ? (
                <div>
                  <label className="block text-[11px] font-medium text-slate-500">
                    Total Infusion Time (minutes)
                  </label>
                  <input
                    type="number"
                    min="5"
                    max="10080"
                    value={targetDurationMin}
                    onChange={(e) => setTargetDurationMin(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-900 focus:border-sky-500 focus:outline-none"
                    required
                  />
                </div>
              ) : (
                <div>
                  <label className="block text-[11px] font-medium text-slate-500">
                    Target Flow Rate (mL/hr)
                  </label>
                  <input
                    type="number"
                    min="1"
                    max="2000"
                    step="1"
                    value={targetRateMlHr}
                    onChange={(e) => setTargetRateMlHr(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-900 focus:border-sky-500 focus:outline-none"
                    required
                  />
                </div>
              )}

              <div>
                <label className="block text-[11px] font-medium text-slate-500">
                  Infusion Status
                </label>
                <select
                  value={status}
                  onChange={(e) => setStatus(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-900 focus:border-sky-500 focus:outline-none"
                >
                  <option value="Active">Active</option>
                  <option value="Paused">Paused</option>
                  <option value="Idle">Idle</option>
                </select>
              </div>
            </div>

            {/* Live formula summary */}
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-sky-50 px-3 py-2 text-xs text-sky-900 border border-sky-100">
              <span>
                Calculated Rate:{" "}
                <strong className="tabular-nums">{computedDropsPerMin.toFixed(1)} drops/min</strong>
              </span>
              <span className="tabular-nums">
                <strong>{computedRate.toFixed(1)} mL/hr</strong> &middot;{" "}
                {Math.round(computedDuration)} min total
              </span>
            </div>
          </div>

          {/* Footer actions */}
          <div className="flex items-center justify-between pt-2">
            {isEdit && onDelete ? (
              <button
                type="button"
                onClick={async () => {
                  await onDelete(initialBed);
                  onClose();
                }}
                className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 px-3.5 py-2 text-xs font-semibold text-red-600 hover:bg-red-50"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Remove Bed
              </button>
            ) : (
              <div />
            )}

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="rounded-xl bg-sky-600 px-5 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-sky-700 disabled:opacity-50"
              >
                {saving ? "Saving..." : isEdit ? "Save Changes" : "Start Monitoring"}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
