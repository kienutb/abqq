import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: process.env.AQBB_API_TARGET || process.env.VITE_API_TARGET || 'http://127.0.0.1:9000',
        changeOrigin: true,
      },
      '/health': {
        target: process.env.AQBB_API_TARGET || process.env.VITE_API_TARGET || 'http://127.0.0.1:9000',
        changeOrigin: true,
      }
    }
  }
});

