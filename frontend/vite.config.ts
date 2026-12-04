import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      "/auth": "http://localhost:8000",
      "/health": "http://localhost:8000",
      "/intake": "http://localhost:8000",
      "/tickets": "http://localhost:8000",
      "/staff": "http://localhost:8000",
      "/approvals": "http://localhost:8000",
      "/analytics": "http://localhost:8000",
      "/admin": "http://localhost:8000",
      "/calculator": "http://localhost:8000",
    },
  },
  test: { environment: "jsdom", setupFiles: "./src/test-setup.ts" },
});