"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { Sidebar } from "./Sidebar";
import { useAuthStore } from "@/stores/authStore";

export function AppShell({ children }: { children: React.ReactNode }) {
  const { token, fetchMe } = useAuthStore();
  const router = useRouter();

  useEffect(() => {
    if (!token) { router.push("/login"); return; }
    fetchMe();
  }, [token]);

  if (!token) return null;

  return (
    <div className="flex min-h-screen" style={{ background: "#0a0d14" }}>
      <Sidebar />
      <main className="flex-1 ml-60 min-h-screen">
        <div className="max-w-[1600px] mx-auto px-8 py-8">
          {children}
        </div>
      </main>
    </div>
  );
}
