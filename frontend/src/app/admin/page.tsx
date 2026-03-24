"use client";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/layout/AppShell";
import { analyticsApi } from "@/lib/api";
import { Settings, Database, Cpu, Zap, Key, Cloud } from "lucide-react";

function ConfigRow({ label, value, masked }: { label: string; value: string; masked?: boolean }) {
  return (
    <div className="flex items-center justify-between py-3" style={{ borderBottom: "1px solid rgba(255,255,255,0.05)" }}>
      <span className="text-sm text-white/50">{label}</span>
      <span className="text-sm font-mono" style={{ color: "rgba(255,255,255,0.7)" }}>
        {masked ? "••••••••" + value.slice(-4) : value}
      </span>
    </div>
  );
}

export default function AdminPage() {
  const { data: dash } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => analyticsApi.dashboard().then(r => r.data),
  });

  return (
    <AppShell>
      <div className="max-w-3xl space-y-8">
        <div>
          <h1 className="font-display text-3xl font-bold text-white">Admin & Settings</h1>
          <p className="text-sm mt-1" style={{ color: "rgba(255,255,255,0.4)" }}>
            System configuration and service status
          </p>
        </div>

        {/* Stats summary */}
        <div className="grid grid-cols-3 gap-4">
          {[
            { label: "Total Documents", value: dash?.total_documents ?? "—", color: "#4361ee", icon: Database },
            { label: "Processed", value: dash?.processed_documents ?? "—", color: "#00f5a0", icon: Cpu },
            { label: "Open Anomalies", value: dash?.pending_anomalies ?? "—", color: "#f97316", icon: Zap },
          ].map(({ label, value, color, icon: Icon }) => (
            <div key={label} className="rounded-2xl p-5" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
              <Icon size={18} style={{ color }} className="mb-3" />
              <div className="font-display text-2xl font-bold text-white">{value}</div>
              <div className="text-xs text-white/40 mt-0.5">{label}</div>
            </div>
          ))}
        </div>

        {/* Service config */}
        <div className="rounded-2xl p-6" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
          <div className="flex items-center gap-2 mb-4">
            <Cloud size={16} style={{ color: "#4361ee" }} />
            <h3 className="font-display font-semibold text-white">Managed Services</h3>
          </div>
          <p className="text-xs text-white/30 mb-4">
            DocMind-X uses cloud-managed services. Configure via environment variables (.env).
          </p>
          <div className="space-y-0">
            {[
              { label: "Database", value: "Supabase PostgreSQL" },
              { label: "Auth", value: "Supabase Auth (JWT)" },
              { label: "File Storage", value: "Supabase Storage" },
              { label: "Cache/Queue", value: "Upstash Redis" },
              { label: "Vector Store", value: "Qdrant Cloud" },
              { label: "LLM Provider", value: "OpenAI / Anthropic (configurable)" },
            ].map(r => <ConfigRow key={r.label} label={r.label} value={r.value} />)}
          </div>
        </div>

        {/* ML config */}
        <div className="rounded-2xl p-6" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
          <div className="flex items-center gap-2 mb-4">
            <Cpu size={16} style={{ color: "#7c3aed" }} />
            <h3 className="font-display font-semibold text-white">ML Configuration</h3>
          </div>
          <div className="space-y-0">
            {[
              { label: "OCR Engine", value: "PaddleOCR (default) / docTR" },
              { label: "Classification", value: "TF-IDF → DistilBERT → LayoutLMv3" },
              { label: "Extraction", value: "Rule-based → LayoutLMv3 Token Class." },
              { label: "Tables", value: "Table Transformer (TATR)" },
              { label: "Embeddings", value: "all-mpnet-base-v2 (Sentence Transformers)" },
              { label: "Anomaly", value: "Isolation Forest + Rule-based" },
              { label: "Donut Pipeline", value: "Disabled (set ENABLE_DONUT_PIPELINE=true)" },
            ].map(r => <ConfigRow key={r.label} label={r.label} value={r.value} />)}
          </div>
        </div>

        {/* Training shortcuts */}
        <div className="rounded-2xl p-6" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
          <div className="flex items-center gap-2 mb-4">
            <Key size={16} style={{ color: "#00d4ff" }} />
            <h3 className="font-display font-semibold text-white">Quick Commands</h3>
          </div>
          <div className="space-y-3">
            {[
              { label: "Train baseline classifier", cmd: "python ml/training/train_classifier.py --model tfidf" },
              { label: "Run full evaluation", cmd: "python ml/evaluation/run_evaluation.py --model all" },
              { label: "Download datasets", cmd: "python scripts/data/download_datasets.py --dataset cord funsd" },
              { label: "Export corrections", cmd: "GET /api/v1/evaluation/corrections-export" },
            ].map(({ label, cmd }) => (
              <div key={label} className="rounded-xl p-4" style={{ background: "#141c2e" }}>
                <div className="text-xs text-white/40 mb-1.5">{label}</div>
                <code className="text-xs font-mono" style={{ color: "#00d4ff" }}>{cmd}</code>
              </div>
            ))}
          </div>
        </div>
      </div>
    </AppShell>
  );
}
