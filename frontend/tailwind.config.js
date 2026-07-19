/** @type {import('tailwindcss').Config} */

export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,ts,vue}"],
  theme: {
    container: {
      center: true,
    },
    extend: {
      colors: {
        // 白色主题调色板
        console: {
          bg: "#f7f8fa",        // 主背景 浅灰白
          panel: "#ffffff",     // 卡片层 纯白
          border: "#e5e7eb",    // 描边 浅灰
          muted: "#6b7280",     // 次要文本 中灰
        },
        signal: {
          amber: "#d97706",     // AI / 高亮 琥珀
          cyan: "#0891b2",      // 用户 / 链接 青
          ok: "#16a34a",        // 成功 绿
          warn: "#d97706",      // 警告 琥珀
          err: "#dc2626",       // 错误 红
        },
      },
      fontFamily: {
        mono: ['"JetBrains Mono"', '"Cascadia Code"', 'Consolas', 'monospace'],
        sans: ['"IBM Plex Sans"', 'system-ui', 'sans-serif'],
      },
      animation: {
        "cursor-blink": "cursor-blink 1s step-end infinite",
        "breathe": "breathe 2.4s ease-in-out infinite",
        "card-in": "card-in 0.32s cubic-bezier(0.22, 1, 0.36, 1)",
        "scan": "scan 6s linear infinite",
      },
      keyframes: {
        "cursor-blink": {
          "0%, 50%": { opacity: "1" },
          "50.01%, 100%": { opacity: "0" },
        },
        "breathe": {
          "0%, 100%": { opacity: "1", transform: "scale(1)" },
          "50%": { opacity: "0.45", transform: "scale(0.85)" },
        },
        "card-in": {
          "0%": { opacity: "0", transform: "translateY(8px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        "scan": {
          "0%": { backgroundPosition: "0 0" },
          "100%": { backgroundPosition: "0 100px" },
        },
      },
    },
  },
  plugins: [],
};
