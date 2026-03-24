"use client";
import { useState, useRef, useEffect } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/layout/AppShell";
import { qaApi, documentsApi } from "@/lib/api";
import type { EvidenceCard } from "@/lib/api";
import { Send, Zap, FileText, BookOpen, Loader2, AlertCircle, ChevronDown, ChevronUp } from "lucide-react";
import toast from "react-hot-toast";

interface Message {
  id: string; role: "user" | "assistant";
  content: string; evidence?: EvidenceCard[]; confidence?: number; isLoading?: boolean;
}

function EvidencePanel({ evidence }: { evidence: EvidenceCard[] }) {
  const [open, setOpen] = useState(false);
  if (!evidence?.length) return null;
  return (
    <div className="mt-3 rounded-xl overflow-hidden" style={{ border: "1px solid rgba(255,255,255,0.08)" }}>
      <button onClick={() => setOpen(!open)}
        className="w-full flex items-center justify-between px-4 py-2.5 text-left transition-colors hover:bg-white/5"
        style={{ background: "rgba(255,255,255,0.03)" }}>
        <div className="flex items-center gap-2 text-xs text-white/50">
          <BookOpen size={12} />
          {evidence.length} evidence source{evidence.length > 1 ? "s" : ""}
        </div>
        {open ? <ChevronUp size={14} className="text-white/30" /> : <ChevronDown size={14} className="text-white/30" />}
      </button>
      {open && (
        <div className="divide-y" style={{ borderColor: "rgba(255,255,255,0.05)" }}>
          {evidence.map((e, i) => (
            <div key={i} className="px-4 py-3">
              <div className="flex items-center justify-between mb-1.5">
                <div className="flex items-center gap-2 text-xs">
                  <FileText size={11} style={{ color: "#4361ee" }} />
                  <span className="text-white/60 font-medium">{e.document_name}</span>
                  {e.page_number && <span className="text-white/25">· Page {e.page_number}</span>}
                  <span className="text-white/25 capitalize">· {e.chunk_type}</span>
                </div>
                <span className="text-xs" style={{ color: e.relevance_score >= 0.7 ? "#00f5a0" : e.relevance_score >= 0.5 ? "#eab308" : "#94a3b8" }}>
                  {(e.relevance_score * 100).toFixed(0)}% relevant
                </span>
              </div>
              <p className="text-xs text-white/45 font-mono leading-relaxed line-clamp-3">{e.content}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

const EXAMPLE_QUESTIONS = [
  "What is the total amount on the most recent invoice?",
  "Which documents have missing mandatory fields?",
  "Show all invoices where line item total doesn't match grand total.",
  "Which vendor appears most frequently in uploaded documents?",
  "List all documents flagged as anomalies with high risk.",
];

export default function QAPage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [selectedDocs, setSelectedDocs] = useState<string[]>([]);
  const bottomRef = useRef<HTMLDivElement>(null);

  const { data: docsData } = useQuery({
    queryKey: ["documents", 1, "done"],
    queryFn: () => documentsApi.list({ status: "done", per_page: 100 }).then(r => r.data),
  });

  const askMutation = useMutation({
    mutationFn: ({ q, docIds }: { q: string; docIds?: string[] }) =>
      qaApi.ask(q, docIds?.length ? docIds : undefined),
    onSuccess: (res, vars) => {
      const { answer, evidence, confidence } = res.data;
      setMessages(m => m.map(msg =>
        msg.isLoading ? { ...msg, content: answer, evidence, confidence, isLoading: false } : msg
      ));
    },
    onError: () => {
      setMessages(m => m.filter(msg => !msg.isLoading));
      toast.error("Failed to get answer");
    },
  });

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);

  const handleSend = (q?: string) => {
    const question = q || input.trim();
    if (!question) return;
    setInput("");
    const userMsg: Message = { id: Math.random().toString(36).slice(2), role: "user", content: question };
    const loadingMsg: Message = { id: Math.random().toString(36).slice(2), role: "assistant", content: "", isLoading: true };
    setMessages(m => [...m, userMsg, loadingMsg]);
    askMutation.mutate({ q: question, docIds: selectedDocs });
  };

  return (
    <AppShell>
      <div className="h-[calc(100vh-8rem)] flex gap-6">
        {/* Sidebar: doc selector */}
        <div className="w-64 flex-shrink-0">
          <div className="rounded-2xl h-full flex flex-col p-4 space-y-3"
            style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
            <div>
              <h3 className="font-display text-sm font-semibold text-white mb-1">Documents</h3>
              <p className="text-xs text-white/35">Select to narrow search, or leave empty for all.</p>
            </div>
            <div className="flex-1 overflow-y-auto space-y-1.5">
              {(docsData?.items || []).map((doc: { id: string; original_name: string; doc_type?: string }) => {
                const selected = selectedDocs.includes(doc.id);
                return (
                  <button key={doc.id} onClick={() => setSelectedDocs(s => selected ? s.filter(i => i !== doc.id) : [...s, doc.id])}
                    className={`w-full flex items-start gap-2.5 px-3 py-2.5 rounded-xl text-left transition-all ${selected ? "text-white" : "text-white/40 hover:text-white/70 hover:bg-white/5"}`}
                    style={selected ? { background: "rgba(67,97,238,0.2)", border: "1px solid rgba(67,97,238,0.3)" } : {}}>
                    <FileText size={13} className="mt-0.5 flex-shrink-0" style={{ color: selected ? "#7c86f7" : undefined }} />
                    <div className="min-w-0">
                      <div className="text-xs truncate">{doc.original_name}</div>
                      {doc.doc_type && <div className="text-xs capitalize" style={{ color: "rgba(255,255,255,0.25)" }}>{doc.doc_type.replace(/_/g," ")}</div>}
                    </div>
                  </button>
                );
              })}
              {!docsData?.items?.length && (
                <p className="text-xs text-white/20 text-center py-4">No processed docs yet</p>
              )}
            </div>
            {selectedDocs.length > 0 && (
              <button onClick={() => setSelectedDocs([])} className="text-xs text-white/30 hover:text-white/60">
                Clear selection ({selectedDocs.length})
              </button>
            )}
          </div>
        </div>

        {/* Chat area */}
        <div className="flex-1 flex flex-col rounded-2xl overflow-hidden"
          style={{ background: "#0f1520", border: "1px solid rgba(255,255,255,0.07)" }}>
          {/* Header */}
          <div className="flex items-center gap-3 px-6 py-4" style={{ borderBottom: "1px solid rgba(255,255,255,0.06)" }}>
            <div className="w-8 h-8 rounded-xl flex items-center justify-center"
              style={{ background: "linear-gradient(135deg, #4361ee, #7c3aed)" }}>
              <Zap size={16} className="text-white" />
            </div>
            <div>
              <h2 className="font-display text-sm font-semibold text-white">Ask DocMind-X</h2>
              <p className="text-xs text-white/35">Evidence-grounded answers · No hallucination</p>
            </div>
          </div>

          {/* Messages */}
          <div className="flex-1 overflow-y-auto px-6 py-4 space-y-5">
            {messages.length === 0 && (
              <div className="h-full flex flex-col items-center justify-center text-center gap-6">
                <div>
                  <h3 className="font-display text-xl font-bold text-white mb-2">Ask about your documents</h3>
                  <p className="text-sm text-white/35">Get answers backed by direct evidence from uploaded files.</p>
                </div>
                <div className="grid grid-cols-1 gap-2 w-full max-w-lg">
                  {EXAMPLE_QUESTIONS.map((q, i) => (
                    <button key={i} onClick={() => handleSend(q)}
                      className="text-left px-4 py-3 rounded-xl text-sm text-white/55 hover:text-white/80 transition-all hover:bg-white/5"
                      style={{ background: "rgba(255,255,255,0.03)", border: "1px solid rgba(255,255,255,0.07)" }}>
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {messages.map((msg) => (
              <div key={msg.id} className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
                <div className={`max-w-2xl ${msg.role === "user" ? "ml-12" : "mr-12"}`}>
                  {msg.role === "user" ? (
                    <div className="px-4 py-3 rounded-2xl rounded-tr-sm text-sm text-white"
                      style={{ background: "linear-gradient(135deg, #4361ee, #7c3aed)" }}>
                      {msg.content}
                    </div>
                  ) : (
                    <div>
                      <div className="flex items-start gap-3">
                        <div className="w-7 h-7 rounded-lg flex items-center justify-center flex-shrink-0 mt-0.5"
                          style={{ background: "rgba(67,97,238,0.2)" }}>
                          <Zap size={13} style={{ color: "#7c86f7" }} />
                        </div>
                        <div className="flex-1 rounded-2xl rounded-tl-sm px-4 py-3 text-sm text-white/80 leading-relaxed"
                          style={{ background: "#141c2e" }}>
                          {msg.isLoading ? (
                            <div className="flex items-center gap-2 text-white/40">
                              <Loader2 size={14} className="animate-spin" />
                              Searching documents and generating answer...
                            </div>
                          ) : (
                            <>
                              <p>{msg.content}</p>
                              {msg.confidence != null && (
                                <div className="mt-2 text-xs text-white/30">
                                  Confidence: <span style={{ color: msg.confidence >= 0.7 ? "#00f5a0" : msg.confidence >= 0.5 ? "#eab308" : "#ef4444" }}>
                                    {msg.confidence >= 0.7 ? "High" : msg.confidence >= 0.5 ? "Medium" : "Low"}
                                  </span>
                                </div>
                              )}
                            </>
                          )}
                        </div>
                      </div>
                      {msg.evidence && <div className="ml-10"><EvidencePanel evidence={msg.evidence} /></div>}
                    </div>
                  )}
                </div>
              </div>
            ))}
            <div ref={bottomRef} />
          </div>

          {/* Input */}
          <div className="px-6 py-4" style={{ borderTop: "1px solid rgba(255,255,255,0.06)" }}>
            <div className="flex gap-3">
              <input value={input} onChange={e => setInput(e.target.value)}
                onKeyDown={e => e.key === "Enter" && !e.shiftKey && handleSend()}
                placeholder="Ask about your documents..."
                className="flex-1 px-4 py-3 rounded-xl text-sm text-white placeholder-white/20 outline-none focus:ring-2 ring-brand-500/40"
                style={{ background: "#141c2e", border: "1px solid rgba(255,255,255,0.08)" }} />
              <button onClick={() => handleSend()}
                disabled={!input.trim() || askMutation.isPending}
                className="px-4 py-3 rounded-xl flex items-center gap-2 text-white font-medium text-sm transition-all hover:opacity-90 disabled:opacity-40"
                style={{ background: "linear-gradient(135deg, #4361ee, #7c3aed)" }}>
                {askMutation.isPending ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />}
              </button>
            </div>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
