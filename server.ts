import 'dotenv/config';
import { spawn, type ChildProcess } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import express, { type Request, type Response } from 'express';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT || 3000);
const FASTAPI_HOST = process.env.FASTAPI_HOST || '127.0.0.1';
const FASTAPI_PORT = Number(process.env.FASTAPI_PORT || 8001);
const IS_PROD = process.env.NODE_ENV === 'production';

let backendProc: ChildProcess | null = null;
let backendReady = false;

function resolveUvicornCommand(): { cmd: string; baseArgs: string[] } {
  const isWindows = process.platform === 'win32';
  const venvDir = path.resolve(__dirname, 'backend/.venv');

  if (isWindows) {
    // Windows virtualenv layout: .venv/Scripts/*.exe
    const venvPython = path.join(venvDir, 'Scripts', 'python.exe');
    if (fs.existsSync(venvPython)) {
      return { cmd: venvPython, baseArgs: ['-m', 'uvicorn'] };
    }
    const venvUvicorn = path.join(venvDir, 'Scripts', 'uvicorn.exe');
    if (fs.existsSync(venvUvicorn)) {
      return { cmd: venvUvicorn, baseArgs: [] };
    }
    return { cmd: 'python', baseArgs: ['-m', 'uvicorn'] };
  }

  // POSIX virtualenv layout: .venv/bin/*
  const venvUvicorn = path.join(venvDir, 'bin', 'uvicorn');
  if (fs.existsSync(venvUvicorn)) {
    return { cmd: venvUvicorn, baseArgs: [] };
  }
  const venvPython = path.join(venvDir, 'bin', 'python');
  if (fs.existsSync(venvPython)) {
    return { cmd: venvPython, baseArgs: ['-m', 'uvicorn'] };
  }
  return { cmd: 'python3', baseArgs: ['-m', 'uvicorn'] };
}

function checkFastApiHealthOnce(): Promise<boolean> {
  return new Promise((resolve) => {
    const req = http.get(
      {
        host: FASTAPI_HOST,
        port: FASTAPI_PORT,
        path: '/api/v1/health',
        timeout: 1500,
      },
      (res) => {
        res.resume();
        resolve((res.statusCode ?? 500) < 500);
      }
    );
    req.on('error', () => resolve(false));
    req.on('timeout', () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function waitForBackend(timeoutMs = 15000): Promise<boolean> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await checkFastApiHealthOnce()) {
      backendReady = true;
      return true;
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  return false;
}

function startFastApiBackend(): void {
  const backendDir = path.resolve(__dirname, 'backend');
  if (!fs.existsSync(backendDir)) {
    console.warn('[server] backend directory not found; skipping Python FastAPI launch.');
    return;
  }

  const { cmd, baseArgs } = resolveUvicornCommand();
  const args = [
    ...baseArgs,
    'app.main:app',
    '--host',
    FASTAPI_HOST,
    '--port',
    String(FASTAPI_PORT),
  ];

  const env: NodeJS.ProcessEnv = {
    ...process.env,
    PYTHONPATH: backendDir,
    APP_ENV: process.env.APP_ENV || (IS_PROD ? 'production' : 'development'),
    ...(process.env.DATABASE_URL ? { DATABASE_URL: process.env.DATABASE_URL } : {}),
    ALLOWED_ORIGINS:
      process.env.ALLOWED_ORIGINS ||
      `http://localhost:${PORT},http://127.0.0.1:${PORT}`,
  };

  console.log(`[server] Starting FastAPI on http://${FASTAPI_HOST}:${FASTAPI_PORT} ...`);
  const child = spawn(cmd, args, {
    cwd: backendDir,
    env,
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  child.stdout?.on('data', (chunk: Buffer) => {
    process.stdout.write(`[fastapi] ${chunk.toString()}`);
  });
  child.stderr?.on('data', (chunk: Buffer) => {
    process.stderr.write(`[fastapi] ${chunk.toString()}`);
  });
  child.on('exit', (code, signal) => {
    backendReady = false;
    backendProc = null;
    console.warn(`[server] FastAPI exited (code=${code}, signal=${signal})`);
  });

  backendProc = child;
}

function stopFastApiBackend(): void {
  if (backendProc && backendProc.exitCode === null) {
    backendProc.kill('SIGTERM');
  }
}

async function ensureBackendRunning(): Promise<boolean> {
  if (backendReady) return true;
  if (await checkFastApiHealthOnce()) {
    backendReady = true;
    return true;
  }
  if (!backendProc) {
    console.log('[server] FastAPI is not running; starting it now...');
    startFastApiBackend();
  }
  return waitForBackend(12000);
}

async function proxyApiRequest(req: Request, res: Response): Promise<void> {
  const ready = await ensureBackendRunning();
  if (!ready) {
    res.status(503).json({
      detail: `Backend Python FastAPI en cours de démarrage ou indisponible sur ${FASTAPI_HOST}:${FASTAPI_PORT}.`,
    });
    return;
  }

  const targetPath = req.originalUrl;
  const headers: Record<string, string | string[] | undefined> = { ...req.headers };
  headers.host = `${FASTAPI_HOST}:${FASTAPI_PORT}`;

  const proxyReq = http.request(
    {
      host: FASTAPI_HOST,
      port: FASTAPI_PORT,
      method: req.method,
      path: targetPath,
      headers,
      timeout: 120000,
    },
    (proxyRes) => {
      res.status(proxyRes.statusCode ?? 502);
      for (const [key, value] of Object.entries(proxyRes.headers)) {
        if (value !== undefined) {
          res.setHeader(key, value);
        }
      }
      proxyRes.pipe(res);
    }
  );

  proxyReq.on('timeout', () => {
    proxyReq.destroy(new Error('Upstream FastAPI request timeout'));
  });

  proxyReq.on('error', (err) => {
    backendReady = false;
    if (!res.headersSent) {
      res.status(502).json({
        detail: `Erreur de connexion au backend FastAPI (${err.message}).`,
      });
    }
  });

  req.pipe(proxyReq);
}

async function bootstrap(): Promise<void> {
  const alreadyUp = await checkFastApiHealthOnce();
  if (!alreadyUp) {
    startFastApiBackend();
    await waitForBackend(12000);
  } else {
    backendReady = true;
    console.log(`[server] Reusing FastAPI backend on http://${FASTAPI_HOST}:${FASTAPI_PORT}`);
  }

  const app = express();

  // Proxy all /api/* requests directly to Python FastAPI before Vite / static handlers
  app.use('/api', (req, res) => {
    void proxyApiRequest(req, res);
  });

  if (!IS_PROD) {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: {
        middlewareMode: true,
        hmr: process.env.DISABLE_HMR !== 'true',
      },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(__dirname, 'dist');
    app.use(express.static(distDir));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  const server = app.listen(PORT, '0.0.0.0', () => {
    console.log(`[server] Smart E-Commerce Intelligence listening on http://0.0.0.0:${PORT}`);
  });

  const shutdown = () => {
    stopFastApiBackend();
    server.close(() => process.exit(0));
  };

  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
  process.on('exit', stopFastApiBackend);
}

bootstrap().catch((err) => {
  console.error('[server] Fatal startup error:', err);
  stopFastApiBackend();
  process.exit(1);
});
