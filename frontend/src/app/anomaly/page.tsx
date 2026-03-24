"use client";
import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { AppShell } from "@/components/layout/AppShell";
import { anomaliesApi } from "@/lib/api";
import type { Anomaly } from "@/lib/api";
import { AlertTriangle, CheckCircle, Filter, ShieldAlert, ShieldCheck, ShieldQuestion, RefreshCw } from "lucide-react";
import { severityColor } from "@/lib/utils";
import toast from "react-hot-toast";

const SEVERITY_ORDER = ["critical", "high", "medium", "low"];

function SeverityIcon({ severity }: { severity: string }) {
  const color = severityColor(severity);
  if (severity === "critical" || severity === "high") return <ShieldAlert size={16} style={{ color }} />;
  if (severity === "medium") return <ShieldQuestion size={16} style={{ color }} />;
  return <ShieldCheck size={16} style={{ color }} />;
}

function AnomalyRow({ anomaly, onReview }: { anomaly: Anomaly & { document_id: string }; onReview: (id: string, outcome: string) => void }) {
  const color = severityColor(anomaly.severity);
  return (
    <div className="p-5 rounded-2xl space-y-3 transition-all hover:scale-[1.005]"
      style={{ background: "#0f1520", border: `1px solid ${color}20` }}>
      <div className="flex items-start justify-between">
        <div className="flex items-center gap-3">
          <SeverityIcon severity={anomaly.severity} />
          <div>
            <div className="text-sm font-semibold text-white capitalize">
              {anomaly.anomaly_type.replace(/_/g, " ")}
            </div>
            <div className="text-xs text-white/35 mt-0.5">
              Doc: <a href={`/documents/${anomaly.document_id}`} className="hover:underline" style={{ color: "#4361ee" }}>
                {anomaly.document_id.slice(0, 8)}...
              </a>
              {anomaly.detection_method && <> · Method: {anomaly.detection_method}</>}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-3">
          {anomaly.risk_score != null && (
            <div className="text-right">
              <div className="text-xs text-white/30 mb-0.5">Risk</div>
              <div className="text-lg font-bold font-mono" style={{ color }}>
                {(anomaly.risk_score * 100).toFixed(0)}%
              </div>
            </div>
          )}
          <span className="px-2.5 py-1 rounded-full text-xs font-semibold uppercase tracking-wide"
            style={{ background: `${color}20`, color, border: `1px solid ${color}30` }}>
            {anomaly.severity}
          </span>
        </div>
      </div>

      {anomaly.description && (
        <p className="text-sm text-white/60 leading-relaxed">{anomaly.description}</p>
      )}

      {anomaly.evidence && Object.keys(anomaly.evidence).length > 0 && (
        <div className="flex flex-wrap gap-2">
          {Object.entries(anomaly.evidence).slice(0, 4).map(([k, v]) => (
            <div key={k} className="px-3 py-1.5 rounded-lg text-xs"
              style={{ background: "rgba(255,255,255,0.04)", border: "1px solid rgba(255,255,255,0.07)" }}>
              <span className="text-white/40">{k}: </span>
              <span className="text-white/70">{String(v)}</span>
            </div>
          ))}
        </div>
      )}

      {!anomaly.is_reviewed && (
        <div className="flex gap-2 pt-1">
          <button onClick={() => onReview(anomaly.id, "confirmed")}
            className="flex-1 py-2 rounded-xl text-xs font-medium text-red-400 hover:bg-red-400/10 transition-colors flex items-center justify-center gap-1.5"
            style={{ border: "1px solid rgba(239,68,68,0.2)" }}>
            <AlertTriangle size={12} /> Confirm Anomaly
          </button>
          <button onClick={() => onReview(anomaly.id, "dismissed")}
            className="flex-1 py-2 rounded-xl text-xs font-medium text-green-400 hover:bg-green-400/10 transition-colors flex items-center justify-center gap-1.5"
            style={{ border: "1px solid rgba(34,197,94,0.2)" }}>
            <CheckCircle size={12} /> Dismiss
          </button>
        </div>
      )}
      {anomaly.is_reviewed && (
        <div className="flex items-center gap-2 text-xs text-white/30">
          <CheckCircle size={12} style={{ color: "#00f5a0" }} />
          Reviewed · {anomaly.review_outcome}
        </div>
      )}
    </div>
  );
}

export default function AnomalyPage() {
  const [severity, setSeverity] = useState("");
  const [type, setType] = useState("");
  const [reviewed, setReviewed] = useState<string>("");
  const qc = useQueryClient();

  const { data, isLoading, refetch } = useQuery({
    queryKey: ["anomalies", severity, type, reviewed],
    queryFn: () => anomaliesApi.list({
      severity: severity || undefined,
      anomaly_type: type || undefined,
      is_reviewed: reviewed === "" ? undefined : reviewed === "true",
    }).then(r => r.data),
  });

  const reviewMutation = useMutation({
    mutationFn: ({ id, outcome }: { id: string; outcome: string }) => anomaliesApi.review(id, outcome),
    onSuccess: () => { toast.success("Review saved"); qc.invalidateQueries({ queryKey: ["anomalies"] }); },
    onError: () => toast.error("Failed to save review"),
  });

  const anomalies: (Anomaly & { document_id: string })[] = data?.items || [];
  const bySeverity = SEVERITY_ORDER.map(s => ({
    sev: s, items: anomalies.filter(a => a.severity === s)
  })).filter(g => g.items.length > 0);

  const countBySev = (s: string) => anomalies.filter(a => a.severity === s).length;

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="font-display text-3xl font-bold text-white">Anomaly Dashboard</h1>
            <p className="text-sm mt-1" style={{ color: "rgba(255,255,255,0.4)" }}>
              {anomalies.filter(a => !a.is_reviewed).length} open · {anomalies.length} total
            </p>
          </div>
          <button onClick={() => refetch()} className="p-2 rounded-xl text-white/40 hover:text-white/70"
            style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.08)" }}>
            <RefreshCw size={16} />
          </button>
        </div>

        {/* Summary tiles */}
        <div className="grid grid-cols-4 gap-4">
          {SEVERITY_ORDER.map(s => {
            const count = countBySev(s);
            const color = severityColor(s);
            return (
              <div key={s} className="rounded-2xl p-5 cursor-pointer transition-all hover:scale-[1.02]"
                onClick={() => setSeverity(severity === s ? "" : s)}
                style={{ background: severity === s ? `${color}12` : "#0f1520",
                  border: `1px solid ${severity === s ? color + "40" : "rgba(255,255,255,0.07)"}` }}>
                <div className="flex items-center justify-between mb-3">
                  <SeverityIcon severity={s} />
                  <span className="text-xs capitalize" style={{ color: "rgba(255,255,255,0.3)" }}>{s}</span>
                </div>
                <div className="font-display text-3xl font-bold" style={{ color }}>{count}</div>
              </div>
            );
          })}
        </div>

        {/* Filters */}
        <div className="flex gap-3">
          <select value={type} onChange={e => setType(e.target.value)}
            className="px-4 py-2.5 rounded-xl text-sm text-white outline-none"
            style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.08)" }}>
            <option value="">All Types</option>
            {["missing_mandatory_field","total_inconsistency","duplicate_reference_number",
              "line_items_total_mismatch","future_date","unusual_amount","high_vendor_frequency","statistical_amount_outlier"
            ].map(t => <option key={t} value={t}>{t.replace(/_/g," ")}</option>)}
          </select>
          <select value={reviewed} onChange={e => setReviewed(e.target.value)}
            className="px-4 py-2.5 rounded-xl text-sm text-white outline-none"
            style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.08)" }}>
            <option value="">All</option>
            <option value="false">Unreviewed</option>
            <option value="true">Reviewed</option>
          </select>
        </div>

        {/* Grouped by severity */}
        {isLoading ? (
          <div className="space-y-3">
            {[1,2,3].map(i => <div key={i} className="skeleton h-32 rounded-2xl" />)}
          </div>
        ) : anomalies.length === 0 ? (
          <div className="text-center py-20">
            <ShieldCheck size={48} className="mx-auto mb-4" style={{ color: "#00f5a0", opacity: 0.5 }} />
            <div className="text-lg font-display font-semibold text-white/50">No anomalies found</div>
            <div className="text-sm text-white/25 mt-1">All documents passed checks, or no filters match.</div>
          </div>
        ) : (
          <div className="space-y-6">
            {bySeverity.map(({ sev, items }) => (
              <div key={sev}>
                <div className="flex items-center gap-2 mb-3">
                  <SeverityIcon severity={sev} />
                  <h3 className="font-display text-sm font-semibold capitalize" style={{ color: severityColor(sev) }}>
                    {sev} Severity
                  </h3>
                  <span className="text-xs text-white/30">({items.length})</span>
                </div>
                <div className="grid grid-cols-2 gap-4">
                  {items.map(a => (
                    <AnomalyRow key={a.id} anomaly={a}
                      onReview={(id, outcome) => reviewMutation.mutate({ id, outcome })} />
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
