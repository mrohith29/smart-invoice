import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // Built straight into the FastAPI app so one process serves both.
  build: { outDir: "../app/static", emptyOutDir: true },
  server: {
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
