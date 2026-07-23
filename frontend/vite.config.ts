import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'path'
import Inspector from 'unplugin-vue-dev-locator/vite'

// https://vite.dev/config/
export default defineConfig({
  build: {
    sourcemap: 'hidden',
  },
  plugins: [
    vue(),
    Inspector(),
  ],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    allowedHosts: [
      '5eb34f94.r21.vip.cpolar.cn'
    ],
      host: true,
    port: 5173,
    proxy: {
      // 将 /agent 请求代理到 FastAPI 后端，避免浏览器跨域
      '/agent': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      // 将 /auth 请求代理到 FastAPI 后端
      '/auth': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
