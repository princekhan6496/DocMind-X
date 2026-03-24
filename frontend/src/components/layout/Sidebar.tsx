"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard, Upload, FileText, Grid3X3, HelpCircle,
  AlertTriangle, BarChart3, Settings, LogOut, Zap, Database,
  GitMerge, FlaskConical
} from "lucide-react";
import { useAuthStore } from "@/stores/authStore";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/dashboard", icon: LayoutDashboard, label: "Dashboard" },
  { href: "/upload", icon: Upload, label: "Upload" },
  { href: "/documents", icon: FileText, label: "Documents" },
  { href: "/batch", icon: Database, label: "Batch Jobs" },
  { href: "/qa", icon: HelpCircle, label: "Ask AI" },
  { href: "/anomaly", icon: AlertTriangle, label: "Anomalies" },
  { href: "/reports", icon: BarChart3, label: "Reports" },
  { href: "/evaluation", icon: FlaskConical, label: "Evaluation" },
  { href: "/admin", icon: Settings, label: "Admin" },
];

export function Sidebar() {
  const pathname = usePathname();
  const logout = useAuthStore(s => s.logout);

  return (
    <aside className="fixed left-0 top-0 h-full w-60 flex flex-col z-40"
      style={{ background: "linear-gradient(180deg, #0f1520 0%, #0a0d14 100%)", borderRight: "1px solid rgba(255,255,255,0.06)" }}>
      {/* Logo */}
      <div className="flex items-center gap-3 px-6 py-5 border-b border-white/5">
        <div className="w-8 h-8 rounded-lg flex items-center justify-center"
          style={{ background: "linear-gradient(135deg, #4361ee, #7c3aed)" }}>
          <Zap size={16} className="text-white" />
        </div>
        <div>
          <div className="font-display font-bold text-white text-sm tracking-wide">DocMind-X</div>
          <div className="text-xs" style={{ color: "rgba(255,255,255,0.35)" }}>v1.0 · AI Platform</div>
        </div>
      </div>

      {/* Nav */}
      <nav className="flex-1 py-4 px-3 space-y-0.5 overflow-y-auto">
        {NAV.map(({ href, icon: Icon, label }) => {
          const active = pathname === href || pathname.startsWith(href + "/");
          return (
            <Link key={href} href={href}
              className={cn(
                "flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-all duration-150",
                active
                  ? "text-white font-medium"
                  : "text-white/40 hover:text-white/75 hover:bg-white/5"
              )}
              style={active ? { background: "rgba(67,97,238,0.15)", color: "#7c86f7" } : {}}>
              <Icon size={16} />
              {label}
              {active && <div className="ml-auto w-1.5 h-1.5 rounded-full bg-brand-500" />}
            </Link>
          );
        })}
      </nav>

      {/* Footer */}
      <div className="px-3 py-4 border-t border-white/5">
        <button onClick={logout}
          className="flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-white/40 hover:text-red-400 hover:bg-red-400/10 transition-all w-full">
          <LogOut size={16} />
          Sign out
        </button>
      </div>
    </aside>
  );
}
