import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// Proxy /api ke backend FastAPI selama pengembangan.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/test/setup.ts",
    css: true,
    restoreMocks: true,
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
