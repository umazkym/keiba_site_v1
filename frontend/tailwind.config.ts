import type { Config } from "tailwindcss";

// 色はロゴのインディゴを軸にした13色（基本9色＋枠番だけの4色）。決まりは DESIGN.md。
// lib/brand.ts・app/globals.css・backend/scripts/brand_tokens.py と同じ値にそろえる。
const config: Config = {
  content: [
    "./pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./lib/**/*.{js,ts,jsx,tsx}",
    "./hooks/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    container: {
      center: true,
      padding: {
        DEFAULT: "1rem",
        sm: "1.5rem",
        lg: "2rem",
      },
    },
    extend: {
      colors: {
        // 基本の9色（2026-12-24 デザイン定義書 第3版）。似た色は1つにまとめ、濃淡の段は同じ値へ向ける。
        // 押す所・選んでいる所・AIの数字：インディゴ。押した時・重ねた時は夜の紺
        brand: {
          DEFAULT: "#4C4EFF",
          50: "#F3F5FA",
          100: "#F3F5FA",
          200: "#E2E5EF",
          300: "#4C4EFF",
          400: "#4C4EFF",
          500: "#4C4EFF",
          600: "#4C4EFF",
          700: "#4C4EFF",
          800: "#0E1440",
          900: "#0E1440",
          950: "#0E1440",
        },
        // 紺：文字と、会場×Rのプレート
        navy: {
          DEFAULT: "#0E1440",
          deep: "#0E1440",
          soft: "#E2E5EF",
        },
        // 夜の面：フッター・コース図・SNS・動画。上に置く薄い字は白を薄めて作る
        night: {
          DEFAULT: "#0E1440",
          sub: "rgb(255 255 255 / 0.72)",
          faint: "rgb(255 255 255 / 0.72)",
          line: "rgb(255 255 255 / 0.16)",
          soft: "rgb(255 255 255 / 0.05)",
        },
        // 中立の色は4つだけ：地 50・100 ／ 線 200・300 ／ 灰（補足の文字）400〜600 ／ 紺（文字）700〜950
        slate: {
          50: "#F3F5FA",
          100: "#F3F5FA",
          200: "#E2E5EF",
          300: "#E2E5EF",
          400: "#5A6183",
          500: "#5A6183",
          600: "#5A6183",
          700: "#0E1440",
          800: "#0E1440",
          900: "#0E1440",
          950: "#0E1440",
        },
        // 競馬の意味の色：緑＝芝・G3、茶＝ダート・地方、赤＝ゴール・G2
        turf: "#1F7F49",
        dirt: "#9A6126",
        goal: "#D42A35",
        grade: { g1: "#4C4EFF", g2: "#D42A35", g3: "#1F7F49", local: "#9A6126" },
        // JRAの枠の色。3枠は赤、6枠は緑と同じ値。青・黄・橙・桃は枠番だけに使う
        waku: {
          1: "#FFFFFF",
          "1-fg": "#0E1440",
          "1-border": "#E2E5EF",
          2: "#0E1440",
          3: "#D42A35",
          4: "#1F5FD1",
          5: "#F5C518",
          "5-fg": "#0E1440",
          "5-border": "#F5C518",
          6: "#1F7F49",
          7: "#EE7D1F",
          "7-fg": "#0E1440",
          8: "#EC5A96",
          "8-fg": "#0E1440",
        },
        primary: "#0E1440",
        secondary: "#5A6183",
        background: "#FFFFFF",
        surface: "#F3F5FA",
        text: {
          DEFAULT: "#0E1440",
          primary: "#0E1440",
          secondary: "#5A6183",
          muted: "#5A6183",
        },
        border: "#E2E5EF",
      },
      // 行間は4段：1／1.4（見出し・行）／1.7（説明）／1.9（記事の本文）
      lineHeight: {
        tight: "1.4",
        snug: "1.4",
        normal: "1.4",
        relaxed: "1.7",
        loose: "1.9",
      },
      fontFamily: {
        // 見出しと数字は next/font で読み込んだ書体を CSS 変数で受ける（app/layout.tsx）
        // 本文は端末の日本語書体（--font-body は globals.css の :root で定義）
        sans: [
          "var(--font-body)",
        ],
        // 見出し：本文と同じゴシック（--font-display は globals.css で本文の書体を指す）
        display: [
          "var(--font-display)",
          "var(--font-body)",
        ],
        // ロゴ文字とホームの大見出しだけの丸ゴシック（app/layout.tsx の M PLUS Rounded 1c）
        brand: [
          "var(--font-brand)",
          "var(--font-body)",
        ],
        num: [
          "var(--font-num)",
          "var(--font-body)",
          "sans-serif",
        ],
        mono: [
          "var(--font-num)",
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "Monaco",
          "monospace"
        ]
      },
      borderRadius: {
        "3xl": "1rem",
        "2xl": "1rem",
        xl: "1rem",
        lg: "0.75rem",
        md: "0.5rem",
        sm: "0.25rem",
      },
      boxShadow: {
        soft: "none",
        elevated: "0 10px 30px -5px rgba(14, 20, 64, 0.10)",
        glow: "none",
      },
      animation: {
        'slide-up': 'slide-up 0.4s ease-out forwards',
      },
      keyframes: {
        'slide-up': {
          '0%': { transform: 'translateY(100%)', opacity: '0' },
          '100%': { transform: 'translateY(0)', opacity: '1' },
        }
      }
    }
  },
  plugins: [
    require("@tailwindcss/forms"),
    require("@tailwindcss/typography"),
  ],
};

export default config;
