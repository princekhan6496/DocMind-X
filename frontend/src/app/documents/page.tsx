"use client";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/layout/AppShell";
import { documentsApi } from "@/lib/api";
import { FileText, Search, Filter, RefreshCw, AlertTriangle, CheckCircle, Clock, ChevronRight, Loader2, X } from "lucide-react";
import { formatDate, formatBytes, statusColor, confidenceColor } from "@/lib/utils";
import Link from "next/link";

const STATUS_LABELS: Record<string, string> = {
  done: "Done", failed: "Failed", pending: "Pending",
  preprocessing: "Preprocessing", ocr: "OCR", classifying: "Classifying",
  extracting: "Extracting", tables: "Tables", embedding: "Embedding",
};

function StatusBadge({ status }: { status: string }) {
  const color = statusColor(status);
  return (
    <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium"
      style={{ background: `${color}15`, color, border: `1px solid ${color}30` }}>
      {status === "done" ? <CheckCircle size={10} /> :
       status === "failed" ? <X size={10} /> :
       ["pending"].includes(status) ? <Clock size={10} /> :
       <Loader2 size={10} className="animate-spin" />}
      {STATUS_LABELS[status] || status}
    </span>
  );
}

export default function DocumentsPage() {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [page, setPage] = useState(1);

  const { data, isLoading, refetch } = useQuery({
    queryKey: ["documents", page, statusFilter, typeFilter],
    queryFn: () => documentsApi.list({ page, per_page: 20, status: statusFilter || undefined, doc_type: typeFilter || undefined }).then(r => r.data),
    refetchInterval: 8000,
  });

  const filtered = (data?.items || []).filter((d: { original_name: string }) =>
    !search || d.original_name.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="font-display text-3xl font-bold text-white">Documents</h1>
            <p className="text-sm mt-1" style={{ color: "rgba(255,255,255,0.4)" }}>
              {data?.total ?? 0} total documents
            </p>
          </div>
          <div className="flex gap-3">
            <button onClick={() => refetch()} className="p-2 rounded-xl text-white/40 hover:text-white/70 transition-colors"
              style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.08)" }}>
              <RefreshCw size={16} />
            </button>
            <Link href="/upload" className="px-4 py-2 rounded-xl text-sm font-medium text-white flex items-center gap-2"
              style={{ background: "#4361ee" }}>
              <FileText size={14} /> Upload New
            </Link>
          </div>
        </div>

        {/* Filters */}
        <div className="flex gap-3">
          <div className="relative flex-1 max-w-xs">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2" style={{ color: "rgba(255,255,255,0.3)" }} />
            <input value={search} onChange={e => setSearch(e.target.value)}
              placeholder="Search documents..."
              className="w-full pl-9 pr-4 py-2.5 rounded-xl text-sm text-white placeholder-white/20 outline-none"
              style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.08)" }} />
          </div>
          <select value={statusFilter} onChange={e => setStatusFilter(e.target.value)}
            className="px-4 py-2.5 rounded-xl text-sm text-white outline-none"
            style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.08)" }}>
            <option value="">All Statuses</option>
            {["done","failed","pending","preprocessing","ocr","classifying","extracting"].map(s => (
              <option key={s} value={s}>{STATUS_LABELS[s]}</option>
            ))}
          </select>
          <select value={typeFilter} onChange={e => setTypeFilter(e.target.value)}
            className="px-4 py-2.5 rounded-xl text-sm text-white outline-none"
            style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.08)" }}>
            <option value="">All Types</option>
            {["invoice","receipt","purchase_order","bank_statement","reimbursement_form","report","salary_slip"].map(t => (
              <option key={t} value={t}>{t.replace(/_/g," ")}</option>
            ))}
          </select>
        </div>

        {/* Table */}
        <div className="rounded-2xl overflow-hidden" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
          <table className="w-full">
            <thead>
              <tr style={{ borderBottom: "1px solid rgba(255,255,255,0.06)" }}>
                {["Document", "Type", "Status", "Confidence", "Fields", "Anomalies", "Uploaded", ""].map(h => (
                  <th key={h} className="text-left px-5 py-3.5 text-xs font-medium" style={{ color: "rgba(255,255,255,0.35)" }}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {isLoading ? (
                Array.from({ length: 5 }).map((_, i) => (
                  <tr key={i}>
                    {Array.from({ length: 8 }).map((_, j) => (
                      <td key={j} className="px-5 py-4"><div className="skeleton h-4 rounded" style={{ width: ["60%","40%","30%","25%","20%","20%","35%","20%"][j] }} /></td>
                    ))}
                  </tr>
                ))
              ) : filtered.length === 0 ? (
                <tr><td colSpan={8} className="px-5 py-16 text-center text-sm text-white/30">
                  No documents found. <Link href="/upload" className="text-brand-500 hover:underline">Upload some.</Link>
                </td></tr>
              ) : (
                filtered.map((doc: { id: string; original_name: string; file_type: string; doc_type?: string; status: string; classification_confidence?: number; field_count: number; anomaly_count: number; created_at: string }) => (
                  <tr key={doc.id} className="hover:bg-white/[0.02] transition-colors"
                    style={{ borderBottom: "1px solid rgba(255,255,255,0.04)" }}>
                    <td className="px-5 py-4">
                      <div className="flex items-center gap-3">
                        <div className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0"
                          style={{ background: "rgba(67,97,238,0.15)" }}>
                          <FileText size={14} style={{ color: "#4361ee" }} />
                        </div>
                        <div className="min-w-0">
                          <div className="text-sm text-white truncate max-w-48">{doc.original_name}</div>
                          <div className="text-xs" style={{ color: "rgba(255,255,255,0.3)" }}>{doc.file_type.toUpperCase()}</div>
                        </div>
                      </div>
                    </td>
                    <td className="px-5 py-4">
                      {doc.doc_type ? (
                        <span className="px-2.5 py-1 rounded-full text-xs capitalize"
                          style={{ background: "rgba(67,97,238,0.15)", color: "#7c86f7" }}>
                          {doc.doc_type.replace(/_/g," ")}
                        </span>
                      ) : <span className="text-white/20 text-xs">—</span>}
                    </td>
                    <td className="px-5 py-4"><StatusBadge status={doc.status} /></td>
                    <td className="px-5 py-4">
                      {doc.classification_confidence != null ? (
                        <div className="flex items-center gap-2">
                          <div className="w-16 h-1.5 rounded-full" style={{ background: "rgba(255,255,255,0.08)" }}>
                            <div className="h-full rounded-full" style={{
                              width: `${(doc.classification_confidence * 100).toFixed(0)}%`,
                              background: confidenceColor(doc.classification_confidence)
                            }} />
                          </div>
                          <span className="text-xs" style={{ color: confidenceColor(doc.classification_confidence) }}>
                            {(doc.classification_confidence * 100).toFixed(0)}%
                          </span>
                        </div>
                      ) : <span className="text-white/20 text-xs">—</span>}
                    </td>
                    <td className="px-5 py-4 text-sm text-white/50">{doc.field_count}</td>
                    <td className="px-5 py-4">
                      {doc.anomaly_count > 0 ? (
                        <span className="flex items-center gap-1.5 text-xs text-orange-400">
                          <AlertTriangle size={12} /> {doc.anomaly_count}
                        </span>
                      ) : <span className="text-white/20 text-xs">—</span>}
                    </td>
                    <td className="px-5 py-4 text-xs" style={{ color: "rgba(255,255,255,0.35)" }}>
                      {formatDate(doc.created_at)}
                    </td>
                    <td className="px-5 py-4">
                      <Link href={`/documents/${doc.id}`}
                        className="p-1.5 rounded-lg transition-colors hover:bg-white/10 text-white/30 hover:text-white/70 flex">
                        <ChevronRight size={16} />
                      </Link>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
          {/* Pagination */}
          {data && data.pages > 1 && (
            <div className="flex items-center justify-between px-5 py-3" style={{ borderTop: "1px solid rgba(255,255,255,0.06)" }}>
              <span className="text-xs text-white/30">Page {data.page} of {data.pages}</span>
              <div className="flex gap-2">
                <button disabled={page === 1} onClick={() => setPage(p => p - 1)}
                  className="px-3 py-1.5 rounded-lg text-xs text-white/50 disabled:opacity-30 hover:bg-white/10 transition-colors">
                  Previous
                </button>
                <button disabled={page >= data.pages} onClick={() => setPage(p => p + 1)}
                  className="px-3 py-1.5 rounded-lg text-xs text-white/50 disabled:opacity-30 hover:bg-white/10 transition-colors">
                  Next
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
