import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': '/src',
    },
  },
  server: {
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            { name: 'three-vendor', test: /node_modules[\\/](three|@react-three)[\\/]/ },
            { name: 'charts-vendor', test: /node_modules[\\/](recharts|d3-.*)[\\/]/ },
            { name: 'motion-vendor', test: /node_modules[\\/](framer-motion|gsap)[\\/]/ },
          ],
        },
      },
    },
  },
})
