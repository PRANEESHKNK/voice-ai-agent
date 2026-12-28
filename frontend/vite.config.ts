import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The browser calls /api on the same address, and Vite passes it on to FastAPI.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": process.env.API_URL ?? "http://127.0.0.1:8000" } },
});
