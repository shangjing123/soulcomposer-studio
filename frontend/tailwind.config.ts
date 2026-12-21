import type { Config } from "tailwindcss";
export default {
  content: ["./src/**/*.{ts,tsx}"],
  theme: { extend: { colors: { vinyl: "#121110", panel: "#1C1A17", amber: "#D97706", ivory: "#F5F0E6" } } },
  plugins: []
} satisfies Config;
