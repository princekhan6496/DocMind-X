import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#f0f4ff",
          100: "#e0e9ff",
          500: "#4361ee",
          600: "#3451d1",
          700: "#2940b8",
          900: "#1a2a8a",
        },
        surface: {
          0: "#0a0d14",
          1: "#0f1520",
          2: "#141c2e",
          3: "#1a2340",
          4: "#212c52",
        },
        accent: {
          cyan: "#00d4ff",
          green: "#00f5a0",
          amber: "#ffb703",
          red: "#ef4444",
          violet: "#a855f7",
        },
      },
      fontFamily: {
        display: ["'Syne'", "system-ui", "sans-serif"],
        body: ["'DM Sans'", "system-ui", "sans-serif"],
        mono: ["'JetBrains Mono'", "monospace"],
      },
      backgroundImage: {
        "grid-pattern": "radial-gradient(circle at 1px 1px, rgba(255,255,255,0.05) 1px, transparent 0)",
        "brand-gradient": "linear-gradient(135deg, #4361ee 0%, #7c3aed 100%)",
        "glow-brand": "radial-gradient(ellipse at 50% 0%, rgba(67,97,238,0.3) 0%, transparent 70%)",
      },
      backgroundSize: {
        "grid": "32px 32px",
      },
      animation: {
        "fade-in": "fadeIn 0.5s ease-out",
        "slide-up": "slideUp 0.4s ease-out",
        "pulse-slow": "pulse 3s cubic-bezier(0.4, 0, 0.6, 1) infinite",
        "shimmer": "shimmer 2s linear infinite",
        "glow": "glow 2s ease-in-out infinite alternate",
      },
      keyframes: {
        fadeIn: { from: { opacity: "0" }, to: { opacity: "1" } },
        slideUp: { from: { opacity: "0", transform: "translateY(20px)" }, to: { opacity: "1", transform: "translateY(0)" } },
        shimmer: { "0%": { backgroundPosition: "-200% 0" }, "100%": { backgroundPosition: "200% 0" } },
        glow: { from: { boxShadow: "0 0 10px rgba(67,97,238,0.4)" }, to: { boxShadow: "0 0 25px rgba(67,97,238,0.8), 0 0 50px rgba(67,97,238,0.3)" } },
      },
      boxShadow: {
        "brand": "0 0 0 1px rgba(67,97,238,0.3), 0 4px 24px rgba(67,97,238,0.15)",
        "card": "0 1px 3px rgba(0,0,0,0.3), 0 8px 24px rgba(0,0,0,0.2)",
        "glow-sm": "0 0 15px rgba(67,97,238,0.4)",
        "glow-cyan": "0 0 15px rgba(0,212,255,0.4)",
        "glow-green": "0 0 15px rgba(0,245,160,0.4)",
      },
    },
  },
  plugins: [],
};
export default config;
