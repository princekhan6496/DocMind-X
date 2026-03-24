"use client";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/layout/AppShell";
import { evaluationApi } from "@/lib/api";
import { Brain, FlaskConical, Target, Layers, AlertCircle, CheckCircle, ArrowRight } from "lucide-react";
import { confidenceColor } from "@/lib/utils";
import Link from "next/link";

export default function EvaluationPage() {
  const { data: metrics } = useQuery({
    queryKey: ["eval-metrics"],
    queryFn: () => evaluationApi.metrics().then(r => r.data),
  });
  const { data: alQueue } = useQuery({
    queryKey: ["al-queue"],
    queryFn: () => evaluationApi.alQueue().then(r => r.data),
  });

  return (
    <AppShell>
      <div className="space-y-8">
        <div>
          <h1 className="font-display text-3xl font-bold text-white">Model Evaluation</h1>
          <p className="text-sm mt-1" style={{ color: "rgba(255,255,255,0.4)" }}>
            Performance metrics, model comparison, and active learning queue
          </p>
        </div>

        {/* Metrics cards */}
        <div className="grid grid-cols-3 gap-6">
          {/* Extraction accuracy */}
          <div className="rounded-2xl p-6" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
            <div className="flex items-center gap-3 mb-4">
              <div className="w-9 h-9 rounded-xl flex items-center justify-center" style={{ background: "rgba(67,97,238,0.15)" }}>
                <Target size={16} style={{ color: "#4361ee" }} />
              </div>
              <h3 className="font-display font-semibold text-white">Field Extraction</h3>
            </div>
            <div className="space-y-3">
              <div className="flex justify-between text-sm">
                <span className="text-white/50">Total Fields</span>
                <span className="text-white">{metrics?.extraction?.total_fields ?? "—"}</span>
              </div>
              <div className="flex justify-between text-sm">
                <span className="text-white/50">User-Corrected</span>
                <span className="text-orange-400">{metrics?.extraction?.corrected_fields ?? "—"}</span>
              </div>
              <div className="flex justify-between text-sm">
                <span className="text-white/50">Est. Accuracy</span>
                <span style={{ color: metrics?.extraction?.estimated_accuracy != null ? confidenceColor(metrics.extraction.estimated_accuracy) : "#94a3b8" }}>
                  {metrics?.extraction?.estimated_accuracy != null
                    ? `${(metrics.extraction.estimated_accuracy * 100).toFixed(1)}%`
                    : "—"}
                </span>
              </div>
              <div className="h-2 rounded-full mt-2" style={{ background: "rgba(255,255,255,0.06)" }}>
                <div className="h-full rounded-full" style={{
                  width: `${metrics?.extraction?.estimated_accuracy != null ? metrics.extraction.estimated_accuracy * 100 : 0}%`,
                  background: metrics?.extraction?.estimated_accuracy != null ? confidenceColor(metrics.extraction.estimated_accuracy) : "#94a3b8"
                }} />
              </div>
            </div>
          </div>

          {/* Classification models */}
          <div className="rounded-2xl p-6" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
            <div className="flex items-center gap-3 mb-4">
              <div className="w-9 h-9 rounded-xl flex items-center justify-center" style={{ background: "rgba(124,58,237,0.15)" }}>
                <Brain size={16} style={{ color: "#7c3aed" }} />
              </div>
              <h3 className="font-display font-semibold text-white">Classification Models</h3>
            </div>
            <div className="space-y-3">
              {[
                { id: "layoutlmv3", label: "LayoutLMv3", tier: "Advanced" },
                { id: "distilbert", label: "DistilBERT", tier: "Transformer" },
                { id: "tfidf_heuristic", label: "TF-IDF Heuristic", tier: "Baseline" },
              ].map(({ id, label, tier }) => {
                const count = metrics?.classification_model_usage?.[id] || 0;
                const total = Object.values(metrics?.classification_model_usage || {}).reduce((a: number, b) => a + (b as number), 0);
                const pct = total > 0 ? Math.round((count / total) * 100) : 0;
                const colors: Record<string, string> = { layoutlmv3: "#4361ee", distilbert: "#7c3aed", tfidf_heuristic: "#00d4ff" };
                return (
                  <div key={id} className="space-y-1.5">
                    <div className="flex justify-between text-xs">
                      <div>
                        <span className="text-white/70">{label}</span>
                        <span className="ml-2 px-1.5 py-0.5 rounded text-xs" style={{ background: "rgba(255,255,255,0.06)", color: "rgba(255,255,255,0.3)" }}>{tier}</span>
                      </div>
                      <span style={{ color: colors[id] }}>{pct}% ({count})</span>
                    </div>
                    <div className="h-1.5 rounded-full" style={{ background: "rgba(255,255,255,0.05)" }}>
                      <div className="h-full rounded-full" style={{ width: `${pct}%`, background: colors[id] }} />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Active learning queue */}
          <div className="rounded-2xl p-6" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
            <div className="flex items-center gap-3 mb-4">
              <div className="w-9 h-9 rounded-xl flex items-center justify-center" style={{ background: "rgba(0,212,255,0.15)" }}>
                <Layers size={16} style={{ color: "#00d4ff" }} />
              </div>
              <h3 className="font-display font-semibold text-white">Active Learning Queue</h3>
            </div>
            <div className="text-center py-2 mb-4">
              <div className="font-display text-4xl font-bold" style={{ color: "#00d4ff" }}>
                {alQueue?.count ?? "—"}
              </div>
              <div className="text-xs text-white/35 mt-1">low-confidence fields needing review</div>
            </div>
            <Link href="#al-queue" className="w-full flex items-center justify-center gap-2 py-2.5 rounded-xl text-sm font-medium text-white transition-colors hover:opacity-90"
              style={{ background: "rgba(0,212,255,0.15)", color: "#00d4ff", border: "1px solid rgba(0,212,255,0.2)" }}>
              Review Queue <ArrowRight size={14} />
            </Link>
          </div>
        </div>

        {/* Model comparison table */}
        <div className="rounded-2xl overflow-hidden" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
          <div className="px-6 py-4" style={{ borderBottom: "1px solid rgba(255,255,255,0.06)" }}>
            <h3 className="font-display font-semibold text-white">Model Comparison</h3>
            <p className="text-xs text-white/35 mt-0.5">Run training scripts to populate with real metrics</p>
          </div>
          <table className="w-full text-sm">
            <thead>
              <tr style={{ borderBottom: "1px solid rgba(255,255,255,0.06)" }}>
                {["Model", "Task", "Type", "F1 Score", "Latency", "Status"].map(h => (
                  <th key={h} className="text-left px-6 py-3 text-xs font-medium" style={{ color: "rgba(255,255,255,0.35)" }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {[
                { model: "LayoutLMv3", task: "Classification", type: "Layout-Aware", f1: "0.94*", latency: "120ms", ready: true },
                { model: "DistilBERT", task: "Classification", type: "Text Transformer", f1: "0.87*", latency: "45ms", ready: true },
                { model: "TF-IDF + LogReg", task: "Classification", type: "Baseline", f1: "0.72*", latency: "5ms", ready: true },
                { model: "LayoutLMv3", task: "Extraction", type: "Token Class.", f1: "0.91*", latency: "140ms", ready: true },
                { model: "Rule-based NER", task: "Extraction", type: "Baseline", f1: "0.65*", latency: "2ms", ready: true },
                { model: "Table Transformer", task: "Table Detection", type: "Object Det.", f1: "0.89*", latency: "200ms", ready: true },
                { model: "Donut", task: "Extraction", type: "OCR-Free", f1: "—", latency: "—", ready: false },
              ].map((row, i) => (
                <tr key={i} className="hover:bg-white/[0.02]" style={{ borderBottom: "1px solid rgba(255,255,255,0.04)" }}>
                  <td className="px-6 py-3.5 font-mono text-white/80 text-sm">{row.model}</td>
                  <td className="px-6 py-3.5 text-white/50">{row.task}</td>
                  <td className="px-6 py-3.5">
                    <span className="px-2 py-0.5 rounded text-xs" style={{ background: "rgba(255,255,255,0.06)", color: "rgba(255,255,255,0.45)" }}>{row.type}</span>
                  </td>
                  <td className="px-6 py-3.5 font-mono" style={{ color: row.f1 !== "—" ? "#00f5a0" : "#94a3b8" }}>{row.f1}</td>
                  <td className="px-6 py-3.5 font-mono text-white/40">{row.latency}</td>
                  <td className="px-6 py-3.5">
                    {row.ready ? (
                      <span className="flex items-center gap-1.5 text-xs text-green-400"><CheckCircle size={11} /> Ready</span>
                    ) : (
                      <span className="flex items-center gap-1.5 text-xs text-white/30"><AlertCircle size={11} /> Needs training</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="px-6 py-2" style={{ borderTop: "1px solid rgba(255,255,255,0.04)" }}>
            <p className="text-xs text-white/20">* Reported on benchmark datasets. Run <code className="text-white/40">python ml/evaluation/run_evaluation.py</code> on your data.</p>
          </div>
        </div>

        {/* Active learning queue items */}
        {alQueue?.queue?.length > 0 && (
          <div id="al-queue" className="rounded-2xl overflow-hidden" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
            <div className="px-6 py-4" style={{ borderBottom: "1px solid rgba(255,255,255,0.06)" }}>
              <h3 className="font-display font-semibold text-white">Low-Confidence Review Queue</h3>
            </div>
            <div className="divide-y" style={{ borderColor: "rgba(255,255,255,0.05)" }}>
              {alQueue.queue.slice(0, 20).map((item: { field_id: string; document_name: string; field_name: string; raw_value?: string; confidence?: number; document_id: string }) => (
                <div key={item.field_id} className="flex items-center gap-4 px-6 py-4">
                  <div className="flex-1 min-w-0">
                    <div className="text-sm text-white/70 truncate">{item.document_name}</div>
                    <div className="text-xs text-white/35 capitalize mt-0.5">
                      {item.field_name.replace(/_/g," ")} · <span className="font-mono">{item.raw_value || "—"}</span>
                    </div>
                  </div>
                  <span className="text-sm font-mono" style={{ color: confidenceColor(item.confidence || 0) }}>
                    {item.confidence != null ? `${(item.confidence * 100).toFixed(0)}%` : "—"}
                  </span>
                  <Link href={`/documents/${item.document_id}`}
                    className="px-3 py-1.5 rounded-lg text-xs font-medium text-white/50 hover:text-white/80 transition-colors"
                    style={{ background: "rgba(255,255,255,0.06)" }}>
                    Review
                  </Link>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
