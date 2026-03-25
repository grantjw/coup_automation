import { defineConfig, Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { spawn, ChildProcess } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

function backendPlugin(): Plugin {
  let proc: ChildProcess | null = null;

  return {
    name: "auto-backend",
    configureServer() {
      const root = path.resolve(__dirname, "..");
      const python = path.join(root, ".venv", "bin", "python");
      const backendDir = path.join(root, "backend");

      proc = spawn(python, ["-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001", "--reload"], {
        cwd: backendDir,
        stdio: ["ignore", "pipe", "pipe"],
        env: { ...process.env, PYTHONUNBUFFERED: "1" },
      });

      proc.stdout?.on("data", (d: Buffer) => {
        process.stdout.write(`[backend] ${d}`);
      });
      proc.stderr?.on("data", (d: Buffer) => {
        process.stderr.write(`[backend] ${d}`);
      });
      proc.on("close", (code) => {
        if (code !== null && code !== 0) {
          console.error(`[backend] exited with code ${code}`);
        }
      });
    },
    buildEnd() {
      if (proc) {
        proc.kill();
        proc = null;
      }
    },
  };
}

export default defineConfig({
  plugins: [react(), backendPlugin()],
  server: {
    port: 5180,
    strictPort: true,
    proxy: {
      "/api": "http://localhost:8001",
      "/health": "http://localhost:8001"
    }
  }
});
