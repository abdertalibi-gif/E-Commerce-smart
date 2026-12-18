import dotenv from 'dotenv';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import express from 'express';
import { apiRouter } from './server/apiRouter';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
dotenv.config({ path: path.resolve(__dirname, 'backend', '.env') });

const PORT = Number(process.env.PORT || 3000);
const IS_PROD = process.env.NODE_ENV === 'production';
const IS_LIVE =
  IS_PROD || ['live', 'production'].includes((process.env.APP_ENV || '').trim().toLowerCase());
const DATABASE_URL = (process.env.DATABASE_URL || '').trim();

if (IS_LIVE && (!DATABASE_URL || DATABASE_URL.toLowerCase().startsWith('sqlite'))) {
  throw new Error('A PostgreSQL DATABASE_URL must be configured for the live runtime.');
}

async function bootstrap(): Promise<void> {
  const app = express();

  app.use('/api/v1', apiRouter);
  app.use('/api', (_req, res) => {
    res.status(404).json({ detail: 'Route API introuvable. Utilisez le préfixe /api/v1.' });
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
    server.close(() => process.exit(0));
  };

  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
}

bootstrap().catch((err) => {
  console.error('[server] Fatal startup error:', err);
  process.exit(1);
});
