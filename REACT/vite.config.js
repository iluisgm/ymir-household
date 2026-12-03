import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  base: './',            // so dist/ works when opened from any folder depth
  build: { outDir: 'dist', chunkSizeWarningLimit: 1200 },
  // Pre-bundle framer-motion together with React from the first run. Left
  // to be discovered mid-session, vite re-bundles it against a second copy
  // of React, and the page fails with "Invalid hook call".
  optimizeDeps: { include: ['react', 'react-dom', 'react-dom/client', 'framer-motion'] },
});
