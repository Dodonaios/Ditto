import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Inside docker compose the twin API is reachable as http://twin:8000.
const twinUrl = process.env.TWIN_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    strictPort: true,
    // The browser only talks to the web server; /api/* is forwarded to the twin API.
    proxy: {
      "/api": {
        target: twinUrl,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
