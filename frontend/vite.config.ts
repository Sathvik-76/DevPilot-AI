import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // "npm run dev" serves only the page, so it passes API calls on to the Python server.
    proxy: Object.fromEntries(["/config", "/runs", "/pull-requests", "/projects"].map((path) => [path, "http://localhost:8000"])),
  },
  test: { environment: "jsdom" },
});
