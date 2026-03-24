"use client";
import { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { AppShell } from "@/components/layout/AppShell";
import { documentsApi } from "@/lib/api";
import type { ExtractedField, Anomaly, Table } from "@/lib/api";
import { FileText, AlertTriangle, Table as TableIcon, Link2, Edit2, Check, X, RefreshCw, ChevronLeft, Loader2, Brain, Zap } from "lucide-react";
import { formatDate, formatBytes, confidenceColor, severityColor } from "@/lib/utils";
import toast from "react-hot-toast";
import Link from "next/link";

function ConfidencePill({ value }: { value?: number }) {
  if (value == null) return <span className="text-white/20 text-xs">—</span>;
  const color = confidenceColor(value);
  return (
    <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-medium"
      style={{ background: `${color}18`, color, border: `1px solid ${color}30` }}>
      {(value * 100).toFixed(0)}%
    </span>
  );
}

function FieldRow({ field, onCorrect }: { field: ExtractedField; onCorrect: (id: string, val: string) => void }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(field.corrected_value || field.normalized_value || field.raw_value || "");
  return (
    <div className="flex items-start gap-3 py-3" style={{ borderBottom: "1px solid rgba(255,255,255,0.05)" }}>
      <div className="w-40 flex-shrink-0">
        <span className="text-xs text-white/40 capitalize">{field.field_name.replace(/_/g," ")}</span>
      </div>
      <div className="flex-1 min-w-0">
        {editing ? (
          <div className="flex items-center gap-2">
            <input value={draft} onChange={e => setDraft(e.target.value)}
              className="flex-1 px-3 py-1.5 rounded-lg text-sm text-white outline-none"
              style={{ background: "#1a2340", border: "1px solid rgba(67,97,238,0.4)" }} />
            <button onClick={() => { onCorrect(field.id, draft); setEditing(false); }}
              className="p-1.5 rounded-lg text-green-400 hover:bg-green-400/10"><Check size={14} /></button>
            <button onClick={() => setEditing(false)}
              className="p-1.5 rounded-lg text-red-400 hover:bg-red-400/10"><X size={14} /></button>
          </div>
        ) : (
          <div className="flex items-center gap-2 group">
            <span className="text-sm text-white truncate">
              {field.is_corrected ? (
                <><span style={{ color: "#00f5a0" }}>{field.corrected_value}</span>
                <span className="text-white/25 line-through ml-2 text-xs">{field.raw_value}</span></>
              ) : field.normalized_value || field.raw_value || <span className="text-white/20">—</span>}
            </span>
            <button onClick={() => setEditing(true)}
              className="opacity-0 group-hover:opacity-100 transition-opacity p-1 rounded text-white/30 hover:text-white/60">
              <Edit2 size={12} />
            </button>
          </div>
        )}
      </div>
      <div className="flex items-center gap-3 flex-shrink-0">
        <ConfidencePill value={field.confidence} />
        {field.extraction_method && (
          <span className="text-xs px-2 py-0.5 rounded" style={{ background: "rgba(255,255,255,0.05)", color: "rgba(255,255,255,0.3)" }}>
            {field.extraction_method.replace(/_/g," ")}
          </span>
        )}
        {field.source_page && <span className="text-xs text-white/25">p.{field.source_page}</span>}
      </div>
    </div>
  );
}

function AnomalyCard({ anomaly }: { anomaly: Anomaly }) {
  const color = severityColor(anomaly.severity);
  return (
    <div className="rounded-xl p-4" style={{ background: `${color}0a`, border: `1px solid ${color}25` }}>
      <div className="flex items-start justify-between mb-2">
        <div className="flex items-center gap-2">
          <AlertTriangle size={14} style={{ color }} />
          <span className="text-sm font-medium capitalize" style={{ color }}>
            {anomaly.anomaly_type.replace(/_/g," ")}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs uppercase font-semibold tracking-wide" style={{ color }}>
            {anomaly.severity}
          </span>
          {anomaly.risk_score != null && (
            <span className="text-xs text-white/40">Risk: {(anomaly.risk_score * 100).toFixed(0)}%</span>
          )}
        </div>
      </div>
      <p className="text-sm text-white/60">{anomaly.description}</p>
      {anomaly.detection_method && (
        <p className="text-xs mt-2 text-white/25">Method: {anomaly.detection_method}</p>
      )}
      {anomaly.evidence && Object.keys(anomaly.evidence).length > 0 && (
        <details className="mt-2">
          <summary className="text-xs text-white/30 cursor-pointer hover:text-white/50">Show evidence</summary>
          <pre className="mt-1 text-xs text-white/40 bg-black/20 rounded p-2 overflow-auto">
            {JSON.stringify(anomaly.evidence, null, 2)}
          </pre>
        </details>
      )}
    </div>
  );
}

function TableView({ table }: { table: Table }) {
  return (
    <div className="rounded-xl overflow-hidden" style={{ border: "1px solid rgba(255,255,255,0.08)" }}>
      <div className="px-4 py-3 flex items-center justify-between" style={{ background: "rgba(255,255,255,0.03)", borderBottom: "1px solid rgba(255,255,255,0.06)" }}>
        <span className="text-sm font-medium text-white">
          Table {table.table_index + 1} · Page {table.page_number}
          {table.table_type && <span className="ml-2 text-white/40 text-xs capitalize">{table.table_type.replace(/_/g," ")}</span>}
        </span>
        <span className="text-xs text-white/30">{table.num_rows} rows × {table.num_cols} cols</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr style={{ borderBottom: "1px solid rgba(255,255,255,0.06)" }}>
              {table.headers.map((h, i) => (
                <th key={i} className="px-4 py-2.5 text-left font-medium" style={{ color: "rgba(255,255,255,0.5)", background: "rgba(255,255,255,0.02)" }}>
                  {h || `Col ${i+1}`}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.slice(0, 15).map((row, r) => (
              <tr key={r} style={{ borderBottom: "1px solid rgba(255,255,255,0.03)" }}>
                {row.map((cell, c) => (
                  <td key={c} className="px-4 py-2 text-white/60">{cell ?? "—"}</td>
                ))}
              </tr>
            ))}
            {table.rows.length > 15 && (
              <tr><td colSpan={table.num_cols} className="px-4 py-2 text-center text-white/25 text-xs">
                +{table.rows.length - 15} more rows
              </td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function DocumentDetailPage({ params }: { params: { id: string } }) {
  const [tab, setTab] = useState<"fields" | "tables" | "anomalies" | "links">("fields");
  const qc = useQueryClient();

  const { data: doc, isLoading, refetch } = useQuery({
    queryKey: ["document", params.id],
    queryFn: () => documentsApi.get(params.id).then(r => r.data),
    refetchInterval: (d) => d && d.status === "done" ? false : 5000,
  });

  const { data: linksData } = useQuery({
    queryKey: ["doc-links", params.id],
    queryFn: () => documentsApi.links(params.id).then(r => r.data),
    enabled: !!doc && doc.status === "done",
  });

  const correctMutation = useMutation({
    mutationFn: ({ fieldId, value }: { fieldId: string; value: string }) =>
      documentsApi.correct(params.id, {
        correction_type: "field_value", target_id: fieldId, corrected_value: value
      }),
    onSuccess: () => { toast.success("Correction saved"); qc.invalidateQueries({ queryKey: ["document", params.id] }); },
    onError: () => toast.error("Failed to save correction"),
  });

  if (isLoading) return (
    <AppShell>
      <div className="flex items-center justify-center h-64">
        <Loader2 size={32} className="animate-spin text-brand-500" />
      </div>
    </AppShell>
  );

  if (!doc) return (
    <AppShell>
      <div className="text-center py-20 text-white/30">Document not found.</div>
    </AppShell>
  );

  const tabs = [
    { id: "fields", label: "Extracted Fields", count: doc.fields?.length },
    { id: "tables", label: "Tables", count: doc.tables?.length },
    { id: "anomalies", label: "Anomalies", count: doc.anomalies?.length },
    { id: "links", label: "Linked Docs", count: linksData?.links?.length },
  ] as const;

  return (
    <AppShell>
      <div className="space-y-6">
        {/* Back + header */}
        <div>
          <Link href="/documents" className="inline-flex items-center gap-1.5 text-sm text-white/40 hover:text-white/70 mb-4">
            <ChevronLeft size={14} /> Documents
          </Link>
          <div className="flex items-start justify-between">
            <div className="flex items-start gap-4">
              <div className="w-12 h-12 rounded-xl flex items-center justify-center"
                style={{ background: "rgba(67,97,238,0.15)" }}>
                <FileText size={22} style={{ color: "#4361ee" }} />
              </div>
              <div>
                <h1 className="font-display text-2xl font-bold text-white">{doc.original_name}</h1>
                <div className="flex items-center gap-3 mt-1">
                  {doc.doc_type && (
                    <span className="px-2.5 py-0.5 rounded-full text-xs capitalize"
                      style={{ background: "rgba(67,97,238,0.15)", color: "#7c86f7" }}>
                      {doc.doc_type.replace(/_/g," ")}
                    </span>
                  )}
                  <span className="text-xs text-white/30">{formatDate(doc.created_at)}</span>
                  <span className="text-xs text-white/30">{formatBytes(doc.file_size_bytes)}</span>
                  {doc.ocr_engine && <span className="text-xs text-white/25">OCR: {doc.ocr_engine}</span>}
                </div>
              </div>
            </div>
            <div className="flex items-center gap-3">
              {doc.classification_confidence != null && (
                <div className="text-right">
                  <div className="text-xs text-white/35 mb-0.5">Classification</div>
                  <div className="flex items-center gap-2">
                    <Brain size={12} style={{ color: confidenceColor(doc.classification_confidence) }} />
                    <span className="text-sm font-medium" style={{ color: confidenceColor(doc.classification_confidence) }}>
                      {(doc.classification_confidence * 100).toFixed(1)}%
                    </span>
                    <span className="text-xs text-white/25">{doc.classification_model}</span>
                  </div>
                </div>
              )}
              {doc.status !== "done" && (
                <div className="flex items-center gap-2 px-3 py-2 rounded-xl text-sm"
                  style={{ background: "#141c2e", border: "1px solid rgba(255,255,255,0.08)" }}>
                  <Loader2 size={14} className="animate-spin" style={{ color: "#4361ee" }} />
                  <span className="text-white/50 capitalize">{doc.status}...</span>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Tabs */}
        <div className="flex gap-1 p-1 rounded-xl" style={{ background: "#0f1520" }}>
          {tabs.map(({ id, label, count }) => (
            <button key={id} onClick={() => setTab(id as typeof tab)}
              className={`flex-1 flex items-center justify-center gap-2 py-2.5 rounded-lg text-sm font-medium transition-all ${tab === id ? "text-white" : "text-white/40 hover:text-white/70"}`}
              style={tab === id ? { background: "#1a2340" } : {}}>
              {label}
              {count != null && count > 0 && (
                <span className="px-1.5 py-0.5 rounded-full text-xs"
                  style={{ background: tab === id ? "rgba(67,97,238,0.3)" : "rgba(255,255,255,0.06)", color: tab === id ? "#7c86f7" : "rgba(255,255,255,0.3)" }}>
                  {count}
                </span>
              )}
            </button>
          ))}
        </div>

        {/* Tab content */}
        <div className="rounded-2xl p-6" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
          {tab === "fields" && (
            <div>
              <div className="flex items-center justify-between mb-4">
                <h3 className="font-display font-semibold text-white">Extracted Fields</h3>
                <span className="text-xs text-white/30">Click the edit icon on any field to correct it</span>
              </div>
              {doc.fields?.length > 0 ? (
                <div>
                  {doc.fields.map((f: ExtractedField) => (
                    <FieldRow key={f.id} field={f} onCorrect={(id, val) => correctMutation.mutate({ fieldId: id, value: val })} />
                  ))}
                </div>
              ) : (
                <p className="text-white/30 text-sm text-center py-8">
                  {doc.status === "done" ? "No fields extracted." : "Extraction in progress..."}
                </p>
              )}
            </div>
          )}

          {tab === "tables" && (
            <div className="space-y-4">
              <h3 className="font-display font-semibold text-white mb-4">Detected Tables</h3>
              {doc.tables?.length > 0 ? (
                doc.tables.map((t: Table) => <TableView key={t.id} table={t} />)
              ) : (
                <p className="text-white/30 text-sm text-center py-8">
                  {doc.status === "done" ? "No tables detected." : "Table detection in progress..."}
                </p>
              )}
            </div>
          )}

          {tab === "anomalies" && (
            <div className="space-y-3">
              <h3 className="font-display font-semibold text-white mb-4">Detected Anomalies</h3>
              {doc.anomalies?.length > 0 ? (
                doc.anomalies.map((a: Anomaly) => <AnomalyCard key={a.id} anomaly={a} />)
              ) : (
                <div className="text-center py-8">
                  <div className="text-green-400 text-sm">✓ No anomalies detected</div>
                  <div className="text-white/25 text-xs mt-1">This document passed all checks</div>
                </div>
              )}
            </div>
          )}

          {tab === "links" && (
            <div className="space-y-3">
              <h3 className="font-display font-semibold text-white mb-4">Cross-Document Links</h3>
              {linksData?.links?.length > 0 ? (
                linksData.links.map((l: { source_doc_id: string; target_doc_id: string; link_type: string; similarity_score?: number; mismatch_details?: Record<string, unknown> }, i: number) => (
                  <div key={i} className="rounded-xl p-4 flex items-center gap-4"
                    style={{ background: "rgba(255,255,255,0.03)", border: "1px solid rgba(255,255,255,0.07)" }}>
                    <Link2 size={16} style={{ color: "#4361ee" }} />
                    <div className="flex-1">
                      <div className="text-sm font-medium text-white capitalize">
                        {l.link_type.replace(/_/g," ")}
                      </div>
                      <div className="text-xs text-white/35 mt-0.5">
                        Linked to: <Link href={`/documents/${l.target_doc_id}`} className="text-brand-400 hover:underline">
                          {l.target_doc_id.slice(0,8)}...
                        </Link>
                      </div>
                    </div>
                    {l.similarity_score != null && (
                      <span className="text-sm" style={{ color: confidenceColor(l.similarity_score) }}>
                        {(l.similarity_score * 100).toFixed(0)}% match
                      </span>
                    )}
                    {l.mismatch_details && Object.keys(l.mismatch_details).length > 0 && (
                      <span className="px-2 py-1 rounded text-xs text-orange-400"
                        style={{ background: "rgba(249,115,22,0.1)" }}>
                        Mismatch detected
                      </span>
                    )}
                  </div>
                ))
              ) : (
                <p className="text-white/30 text-sm text-center py-8">No linked documents found.</p>
              )}
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
