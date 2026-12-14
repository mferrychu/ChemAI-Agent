import type { E2EConfig } from 'e2e';
import { web } from '@e2e-dev/web';

const app = process.env.APP_URL
  ? { url: process.env.APP_URL }
  : {
    url: 'http://127.0.0.1:5196',
    command: {
      executable: 'node',
      args: ['frontend/node_modules/vite/bin/vite.js', 'frontend', '--mode', 'e2e', '--host', '127.0.0.1', '--port', '{port}', '--strictPort'],
      log: '.e2e/logs/frontend.log',
      reuseExisting: false,
    },
  };

export default {
  targets: [{ engine: web(), app }],
} satisfies E2EConfig;
