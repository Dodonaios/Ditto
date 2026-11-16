import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Inside docker compose the twin API is reachable as http://twin:8000.
const twinUrl = process.env.TWIN_URL ?? "http://localhost:8000";
const builderUrl = process.env.BUILDER_URL ?? "http://localhost:8100";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    strictPort: true,
    // The browser only talks to the web server: /api/build/* goes to the builder,
    // the rest of /api/* to the twin API.
    proxy: {
      "/api/build": {
        target: builderUrl,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api\/build/, ""),
      },
      "/api": {
        target: twinUrl,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
