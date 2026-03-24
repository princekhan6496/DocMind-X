"use client";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/layout/AppShell";
import { analyticsApi, evaluationApi } from "@/lib/api";
import { FileText, AlertTriangle, CheckCircle, Clock, TrendingUp, Zap, GitMerge, Brain } from "lucide-react";
import { formatDate } from "@/lib/utils";
import { AreaChart, Area, PieChart, Pie, Cell, Tooltip, ResponsiveContainer, XAxis, YAxis } from "recharts";

const SEVERITY_COLORS: Record<string, string> = {
  critical: "#ef4444", high: "#f97316", medium: "#eab308", low: "#22c55e"
};

function StatCard({ icon: Icon, label, value, sub, color }: {
  icon: React.ElementType; label: string; value: string | number; sub?: string; color: string;
}) {
  return (
    <div className="rounded-2xl p-6" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
      <div className="flex items-start justify-between mb-4">
        <div className="w-10 h-10 rounded-xl flex items-center justify-center"
          style={{ background: `${color}20` }}>
          <Icon size={18} style={{ color }} />
        </div>
      </div>
      <div className="font-display text-3xl font-bold text-white mb-1">{value}</div>
      <div className="text-sm font-medium text-white/60">{label}</div>
      {sub && <div className="text-xs mt-1" style={{ color: "rgba(255,255,255,0.3)" }}>{sub}</div>}
    </div>
  );
}

export default function DashboardPage() {
  const { data: dash } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => analyticsApi.dashboard().then(r => r.data),
    refetchInterval: 15_000,
  });
  const { data: metrics } = useQuery({
    queryKey: ["eval-metrics"],
    queryFn: () => evaluationApi.metrics().then(r => r.data),
  });

  const docTypeData = Object.entries(dash?.doc_type_distribution || {}).map(([name, value]) => ({ name, value }));
  const typeColors = ["#4361ee","#7c3aed","#00d4ff","#00f5a0","#ffb703","#ef4444","#f97316","#22c55e","#a855f7","#06b6d4"];

  return (
    <AppShell>
      <div className="space-y-8">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div>
            <h1 className="font-display text-3xl font-bold text-white">Dashboard</h1>
            <p className="text-sm mt-1" style={{ color: "rgba(255,255,255,0.4)" }}>
              Real-time document intelligence overview
            </p>
          </div>
          <div className="flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-mono"
            style={{ background: "#0f1520", border: "1px solid rgba(0,245,160,0.2)", color: "#00f5a0" }}>
            <div className="w-2 h-2 rounded-full bg-green-400 animate-pulse" />
            Pipeline Active
          </div>
        </div>

        {/* Stat cards */}
        <div className="grid grid-cols-4 gap-4">
          <StatCard icon={FileText} label="Total Documents" value={dash?.total_documents ?? "—"} color="#4361ee" />
          <StatCard icon={CheckCircle} label="Processed" value={dash?.processed_documents ?? "—"} sub="Successfully analyzed" color="#00f5a0" />
          <StatCard icon={AlertTriangle} label="Open Anomalies" value={dash?.pending_anomalies ?? "—"} sub="Needs review" color="#f97316" />
          <StatCard icon={Brain} label="Field Accuracy" value={metrics?.extraction?.estimated_accuracy != null ? `${(metrics.extraction.estimated_accuracy * 100).toFixed(1)}%` : "—"} sub="Based on corrections" color="#a855f7" />
        </div>

        {/* Charts row */}
        <div className="grid grid-cols-3 gap-6">
          {/* Doc type distribution */}
          <div className="rounded-2xl p-6" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
            <h3 className="font-display font-semibold text-white mb-4">Document Types</h3>
            {docTypeData.length > 0 ? (
              <div>
                <ResponsiveContainer width="100%" height={160}>
                  <PieChart>
                    <Pie data={docTypeData} cx="50%" cy="50%" innerRadius={50} outerRadius={70} paddingAngle={3} dataKey="value">
                      {docTypeData.map((_, i) => (
                        <Cell key={i} fill={typeColors[i % typeColors.length]} />
                      ))}
                    </Pie>
                    <Tooltip contentStyle={{ background: "#141c2e", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 8, color: "#fff", fontSize: 12 }} />
                  </PieChart>
                </ResponsiveContainer>
                <div className="mt-2 space-y-1.5">
                  {docTypeData.slice(0, 5).map((d, i) => (
                    <div key={d.name} className="flex items-center justify-between text-xs">
                      <div className="flex items-center gap-2">
                        <div className="w-2 h-2 rounded-full" style={{ background: typeColors[i % typeColors.length] }} />
                        <span className="text-white/60 capitalize">{d.name.replace(/_/g, " ")}</span>
                      </div>
                      <span className="text-white/40">{d.value as number}</span>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="h-40 flex items-center justify-center text-white/20 text-sm">
                No documents yet
              </div>
            )}
          </div>

          {/* Anomaly breakdown */}
          <div className="rounded-2xl p-6" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
            <h3 className="font-display font-semibold text-white mb-4">Anomaly Types</h3>
            {metrics?.anomaly_type_distribution && Object.keys(metrics.anomaly_type_distribution).length > 0 ? (
              <div className="space-y-3">
                {Object.entries(metrics.anomaly_type_distribution).map(([type, count]) => (
                  <div key={type} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="text-white/60 capitalize">{type.replace(/_/g, " ")}</span>
                      <span className="text-white/40">{count as number}</span>
                    </div>
                    <div className="h-1.5 rounded-full" style={{ background: "rgba(255,255,255,0.05)" }}>
                      <div className="h-full rounded-full" style={{
                        width: `${Math.min(100, ((count as number) / Math.max(...Object.values(metrics.anomaly_type_distribution) as number[])) * 100)}%`,
                        background: "#f97316"
                      }} />
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="h-40 flex items-center justify-center text-white/20 text-sm">No anomalies detected</div>
            )}
          </div>

          {/* Model usage */}
          <div className="rounded-2xl p-6" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
            <h3 className="font-display font-semibold text-white mb-4">Classification Models</h3>
            {metrics?.classification_model_usage && Object.keys(metrics.classification_model_usage).length > 0 ? (
              <div className="space-y-4">
                {Object.entries(metrics.classification_model_usage).map(([model, count]) => {
                  const total = Object.values(metrics.classification_model_usage).reduce((a, b) => a + (b as number), 0);
                  const pct = Math.round(((count as number) / total) * 100);
                  const colors: Record<string, string> = { layoutlmv3: "#4361ee", distilbert: "#7c3aed", tfidf_heuristic: "#00d4ff" };
                  return (
                    <div key={model} className="space-y-1.5">
                      <div className="flex justify-between text-xs">
                        <span className="text-white/60">{model}</span>
                        <span style={{ color: colors[model] || "#94a3b8" }}>{pct}%</span>
                      </div>
                      <div className="h-2 rounded-full" style={{ background: "rgba(255,255,255,0.05)" }}>
                        <div className="h-full rounded-full transition-all" style={{ width: `${pct}%`, background: colors[model] || "#94a3b8" }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="h-40 flex items-center justify-center text-white/20 text-sm">No model data</div>
            )}
          </div>
        </div>

        {/* Quick actions */}
        <div className="rounded-2xl p-6" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
          <h3 className="font-display font-semibold text-white mb-4">Quick Actions</h3>
          <div className="grid grid-cols-4 gap-4">
            {[
              { href: "/upload", icon: FileText, label: "Upload Documents", color: "#4361ee", desc: "Single or batch upload" },
              { href: "/qa", icon: Zap, label: "Ask a Question", color: "#a855f7", desc: "Evidence-grounded QA" },
              { href: "/anomaly", icon: AlertTriangle, label: "Review Anomalies", color: "#f97316", desc: "Flag suspicious patterns" },
              { href: "/reports", icon: TrendingUp, label: "Generate Report", color: "#00f5a0", desc: "Prompt-based export" },
            ].map(({ href, icon: Icon, label, color, desc }) => (
              <a key={href} href={href}
                className="p-4 rounded-xl transition-all hover:scale-[1.02] cursor-pointer"
                style={{ background: "#141c2e", border: "1px solid rgba(255,255,255,0.06)" }}>
                <div className="w-9 h-9 rounded-lg flex items-center justify-center mb-3"
                  style={{ background: `${color}20` }}>
                  <Icon size={16} style={{ color }} />
                </div>
                <div className="text-sm font-semibold text-white mb-0.5">{label}</div>
                <div className="text-xs" style={{ color: "rgba(255,255,255,0.35)" }}>{desc}</div>
              </a>
            ))}
          </div>
        </div>
      </div>
    </AppShell>
  );
}
