import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";
export function cn(...inputs: ClassValue[]) { return twMerge(clsx(inputs)); }
export function formatBytes(b: number): string {
  if (b < 1024) return b + " B";
  if (b < 1024 ** 2) return (b / 1024).toFixed(1) + " KB";
  return (b / 1024 ** 2).toFixed(1) + " MB";
}
export function formatDate(s: string): string {
  return new Date(s).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}
export function severityColor(s: string): string {
  return { critical: "#ef4444", high: "#f97316", medium: "#eab308", low: "#22c55e" }[s] || "#94a3b8";
}
export function statusColor(s: string): string {
  return { done: "#00f5a0", failed: "#ef4444", pending: "#94a3b8",
           preprocessing: "#4361ee", ocr: "#4361ee", classifying: "#4361ee",
           extracting: "#4361ee", tables: "#4361ee", embedding: "#4361ee" }[s] || "#94a3b8";
}
export function confidenceColor(c: number): string {
  if (c >= 0.8) return "#00f5a0";
  if (c >= 0.6) return "#eab308";
  return "#ef4444";
}
