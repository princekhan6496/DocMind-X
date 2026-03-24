"use client";
import { useState, useCallback } from "react";
import { useDropzone } from "react-dropzone";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AppShell } from "@/components/layout/AppShell";
import { documentsApi } from "@/lib/api";
import { Upload, X, FileText, Image, File, CheckCircle, AlertCircle, Loader2 } from "lucide-react";
import { formatBytes } from "@/lib/utils";
import toast from "react-hot-toast";
import { useRouter } from "next/navigation";

interface QueuedFile { file: File; id: string; status: "queued" | "uploading" | "done" | "error"; docId?: string; error?: string; }

function FileIcon({ type }: { type: string }) {
  if (type === "application/pdf") return <FileText size={20} className="text-red-400" />;
  if (type.startsWith("image/")) return <Image size={20} className="text-blue-400" />;
  return <File size={20} className="text-white/40" />;
}

export default function UploadPage() {
  const [queue, setQueue] = useState<QueuedFile[]>([]);
  const [mode, setMode] = useState<"single" | "batch">("single");
  const router = useRouter();
  const qc = useQueryClient();

  const uploadMutation = useMutation({
    mutationFn: async (item: QueuedFile) => {
      const fd = new FormData();
      fd.append("file", item.file);
      const { data } = await documentsApi.upload(fd);
      return data;
    },
    onSuccess: (data, item) => {
      setQueue(q => q.map(f => f.id === item.id ? { ...f, status: "done", docId: data.document_id } : f));
      qc.invalidateQueries({ queryKey: ["documents"] });
    },
    onError: (err: unknown, item) => {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail || "Upload failed";
      setQueue(q => q.map(f => f.id === item.id ? { ...f, status: "error", error: msg } : f));
    },
  });

  const batchMutation = useMutation({
    mutationFn: async (items: QueuedFile[]) => {
      const fd = new FormData();
      items.forEach(i => fd.append("files", i.file));
      const { data } = await documentsApi.uploadBatch(fd);
      return data;
    },
    onSuccess: () => {
      toast.success("Batch uploaded successfully");
      qc.invalidateQueries({ queryKey: ["documents"] });
      router.push("/documents");
    },
  });

  const onDrop = useCallback((accepted: File[]) => {
    const newFiles: QueuedFile[] = accepted.map(f => ({
      file: f, id: Math.random().toString(36).slice(2), status: "queued"
    }));
    setQueue(q => [...q, ...newFiles]);
  }, []);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: { "application/pdf": [".pdf"], "image/*": [".png", ".jpg", ".jpeg", ".tiff"],
              "text/csv": [".csv"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"] },
    maxSize: 50 * 1024 * 1024,
    multiple: mode === "batch",
  });

  const handleUpload = async () => {
    if (queue.length === 0) { toast.error("Add files first"); return; }
    if (mode === "batch") {
      setQueue(q => q.map(f => ({ ...f, status: "uploading" })));
      await batchMutation.mutateAsync(queue);
    } else {
      for (const item of queue.filter(f => f.status === "queued")) {
        setQueue(q => q.map(f => f.id === item.id ? { ...f, status: "uploading" } : f));
        await uploadMutation.mutateAsync(item);
      }
    }
  };

  const removeFile = (id: string) => setQueue(q => q.filter(f => f.id !== id));
  const allDone = queue.length > 0 && queue.every(f => f.status === "done");
  const anyUploading = queue.some(f => f.status === "uploading");

  return (
    <AppShell>
      <div className="max-w-3xl mx-auto space-y-6">
        <div>
          <h1 className="font-display text-3xl font-bold text-white">Upload Documents</h1>
          <p className="text-sm mt-1" style={{ color: "rgba(255,255,255,0.4)" }}>
            Supported: PDF, PNG, JPG, TIFF, CSV, XLSX · Max 50MB per file
          </p>
        </div>

        {/* Mode toggle */}
        <div className="flex gap-3">
          {(["single","batch"] as const).map(m => (
            <button key={m} onClick={() => setMode(m)}
              className={`px-5 py-2 rounded-xl text-sm font-medium transition-all ${mode === m ? "text-white" : "text-white/40 hover:text-white/70"}`}
              style={mode === m ? { background: "#4361ee" } : { background: "#0f1520", border: "1px solid rgba(255,255,255,0.08)" }}>
              {m === "single" ? "Single Upload" : "Batch Upload"}
            </button>
          ))}
        </div>

        {/* Drop zone */}
        <div {...getRootProps()} className="cursor-pointer transition-all rounded-2xl p-12 text-center"
          style={{
            border: `2px dashed ${isDragActive ? "#4361ee" : "rgba(255,255,255,0.12)"}`,
            background: isDragActive ? "rgba(67,97,238,0.08)" : "#0f1520",
            outline: "none",
          }}>
          <input {...getInputProps()} />
          <div className="flex flex-col items-center gap-4">
            <div className="w-16 h-16 rounded-2xl flex items-center justify-center"
              style={{ background: isDragActive ? "rgba(67,97,238,0.2)" : "rgba(255,255,255,0.04)", border: "1px solid rgba(255,255,255,0.08)" }}>
              <Upload size={28} style={{ color: isDragActive ? "#4361ee" : "rgba(255,255,255,0.3)" }} />
            </div>
            <div>
              <p className="text-white font-medium">
                {isDragActive ? "Drop files here" : "Drag & drop files, or click to browse"}
              </p>
              <p className="text-sm mt-1" style={{ color: "rgba(255,255,255,0.35)" }}>
                {mode === "batch" ? "Select multiple files for batch processing" : "Select a single document"}
              </p>
            </div>
          </div>
        </div>

        {/* Queue */}
        {queue.length > 0 && (
          <div className="rounded-2xl overflow-hidden" style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
            <div className="px-5 py-3 border-b flex items-center justify-between" style={{ borderColor: "rgba(255,255,255,0.06)" }}>
              <span className="text-sm font-medium text-white">{queue.length} file{queue.length > 1 ? "s" : ""} queued</span>
              {!anyUploading && <button onClick={() => setQueue([])} className="text-xs text-white/30 hover:text-white/60">Clear all</button>}
            </div>
            <div className="divide-y" style={{ borderColor: "rgba(255,255,255,0.05)" }}>
              {queue.map(item => (
                <div key={item.id} className="flex items-center gap-4 px-5 py-3">
                  <FileIcon type={item.file.type} />
                  <div className="flex-1 min-w-0">
                    <div className="text-sm text-white truncate">{item.file.name}</div>
                    <div className="text-xs" style={{ color: "rgba(255,255,255,0.35)" }}>{formatBytes(item.file.size)}</div>
                  </div>
                  {item.status === "queued" && (
                    <button onClick={() => removeFile(item.id)} className="text-white/20 hover:text-white/60">
                      <X size={14} />
                    </button>
                  )}
                  {item.status === "uploading" && <Loader2 size={16} className="animate-spin text-brand-500" />}
                  {item.status === "done" && (
                    <div className="flex items-center gap-2">
                      <CheckCircle size={16} style={{ color: "#00f5a0" }} />
                      {item.docId && (
                        <a href={`/documents/${item.docId}`} className="text-xs hover:underline" style={{ color: "#4361ee" }}>View</a>
                      )}
                    </div>
                  )}
                  {item.status === "error" && (
                    <div className="flex items-center gap-2" title={item.error}>
                      <AlertCircle size={16} className="text-red-400" />
                      <span className="text-xs text-red-400 max-w-32 truncate">{item.error}</span>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Upload button */}
        {queue.length > 0 && !allDone && (
          <button onClick={handleUpload} disabled={anyUploading}
            className="w-full py-3.5 rounded-xl font-semibold text-white flex items-center justify-center gap-2 transition-all hover:opacity-90 disabled:opacity-50"
            style={{ background: "linear-gradient(135deg, #4361ee, #7c3aed)" }}>
            {anyUploading ? <><Loader2 size={16} className="animate-spin" /> Processing...</> : <><Upload size={16} /> Upload & Analyze {queue.length > 1 ? `${queue.length} Files` : "File"}</>}
          </button>
        )}

        {allDone && (
          <div className="rounded-2xl p-5 flex items-center gap-4" style={{ background: "rgba(0,245,160,0.08)", border: "1px solid rgba(0,245,160,0.2)" }}>
            <CheckCircle size={24} style={{ color: "#00f5a0" }} />
            <div>
              <div className="text-sm font-semibold" style={{ color: "#00f5a0" }}>Upload complete! Pipeline running.</div>
              <div className="text-xs mt-0.5" style={{ color: "rgba(255,255,255,0.4)" }}>Documents are being preprocessed, OCR'd, classified, and analyzed.</div>
            </div>
            <a href="/documents" className="ml-auto px-4 py-2 rounded-xl text-sm font-medium text-white"
              style={{ background: "#4361ee" }}>View Documents</a>
          </div>
        )}
      </div>
    </AppShell>
  );
}
