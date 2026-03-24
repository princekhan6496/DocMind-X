import { create } from "zustand";
import { persist } from "zustand/middleware";
import { authApi } from "@/lib/api";

interface User { user_id: string; email: string; role: string; }

interface AuthState {
  user: User | null;
  token: string | null;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, full_name?: string) => Promise<void>;
  logout: () => void;
  fetchMe: () => Promise<void>;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      user: null, token: null, isLoading: false,
      login: async (email, password) => {
        set({ isLoading: true });
        try {
          const { data } = await authApi.login(email, password);
          localStorage.setItem("docmindx_token", data.access_token);
          set({ token: data.access_token, user: { user_id: data.user_id, email: data.email, role: "user" } });
        } finally { set({ isLoading: false }); }
      },
      register: async (email, password, full_name) => {
        set({ isLoading: true });
        try {
          const { data } = await authApi.register(email, password, full_name);
          localStorage.setItem("docmindx_token", data.access_token);
          set({ token: data.access_token, user: { user_id: data.user_id, email: data.email || email, role: "user" } });
        } finally { set({ isLoading: false }); }
      },
      logout: () => {
        localStorage.removeItem("docmindx_token");
        set({ user: null, token: null });
        window.location.href = "/login";
      },
      fetchMe: async () => {
        try {
          const { data } = await authApi.me();
          set({ user: data });
        } catch { get().logout(); }
      },
    }),
    { name: "docmindx-auth", partialize: (s) => ({ token: s.token, user: s.user }) }
  )
);
