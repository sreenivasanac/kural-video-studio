import { resolve } from 'node:path';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  if (mode === 'background') {
    return {
      publicDir: false,
      build: {
        outDir: 'dist',
        emptyOutDir: false,
        sourcemap: false,
        minify: true,
        rollupOptions: {
          input: resolve(__dirname, 'src/background/serviceWorker.ts'),
          output: {
            format: 'es',
            entryFileNames: 'background.js',
            inlineDynamicImports: true,
          },
        },
      },
    };
  }

  if (mode === 'content') {
    return {
      publicDir: false,
      build: {
        outDir: 'dist',
        emptyOutDir: false,
        sourcemap: false,
        minify: true,
        rollupOptions: {
          input: resolve(__dirname, 'src/content/contentScript.ts'),
          output: {
            format: 'iife',
            name: 'KuralContentScript',
            entryFileNames: 'contentScript.js',
            inlineDynamicImports: true,
          },
        },
      },
    };
  }

  return {
    plugins: [react()],
    base: './',
    publicDir: 'public',
    build: {
      outDir: 'dist',
      emptyOutDir: true,
      sourcemap: false,
      rollupOptions: {
        input: {
          index: resolve(__dirname, 'index.html'),
        },
      },
    },
  };
});
