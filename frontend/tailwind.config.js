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
        // 工业终端调色板
        console: {
          bg: "#0d0f12",        // 主背景 深炭灰
          panel: "#1a1d23",     // 卡片层
          border: "#2a2f38",    // 描边
          muted: "#6b7280",     // 次要文本
        },
        signal: {
          amber: "#ffb000",     // AI / 高亮 霓虹琥珀
          cyan: "#4dd0e1",      // 用户 / 链接 信号青
          ok: "#7bd88f",        // 成功
          warn: "#ffb000",      // 警告
          err: "#ff5f56",       // 错误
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
