/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        border: "hsl(var(--border) / <alpha-value>)",
        input: "hsl(var(--input) / <alpha-value>)",
        ring: "hsl(var(--ring) / <alpha-value>)",
        background: "hsl(var(--background) / <alpha-value>)",
        foreground: "hsl(var(--foreground) / <alpha-value>)",
        surface: "hsl(var(--surface) / <alpha-value>)",
        sidebar: "hsl(var(--sidebar) / <alpha-value>)",
        stage: "hsl(var(--stage) / <alpha-value>)",
        primary: {
          DEFAULT: "hsl(var(--primary) / <alpha-value>)",
          hover: "hsl(var(--primary-hover) / <alpha-value>)",
          foreground: "hsl(var(--primary-foreground) / <alpha-value>)",
          soft: "hsl(var(--primary-soft) / <alpha-value>)",
        },
        secondary: {
          DEFAULT: "hsl(var(--secondary) / <alpha-value>)",
          foreground: "hsl(var(--secondary-foreground) / <alpha-value>)",
        },
        muted: {
          DEFAULT: "hsl(var(--muted) / <alpha-value>)",
          foreground: "hsl(var(--muted-foreground) / <alpha-value>)",
        },
        card: {
          DEFAULT: "hsl(var(--card) / <alpha-value>)",
          foreground: "hsl(var(--card-foreground) / <alpha-value>)",
        },
        destructive: {
          DEFAULT: "hsl(var(--destructive) / <alpha-value>)",
          foreground: "hsl(var(--destructive-foreground) / <alpha-value>)",
        },
        success: {
          DEFAULT: "hsl(var(--success) / <alpha-value>)",
          foreground: "hsl(var(--success-foreground) / <alpha-value>)",
        },
        warning: {
          DEFAULT: "hsl(var(--warning) / <alpha-value>)",
          foreground: "hsl(var(--warning-foreground) / <alpha-value>)",
        },
        danger: {
          DEFAULT: "hsl(var(--danger) / <alpha-value>)",
          foreground: "hsl(var(--danger-foreground) / <alpha-value>)",
        },
        info: {
          DEFAULT: "hsl(var(--info) / <alpha-value>)",
          foreground: "hsl(var(--info-foreground) / <alpha-value>)",
        },
        /* Agent 辅助识别色：仅在缺少主题色时使用，保持低饱和以便并列展示 */
        agent: {
          1: "hsl(var(--agent-1) / <alpha-value>)",
          2: "hsl(var(--agent-2) / <alpha-value>)",
          3: "hsl(var(--agent-3) / <alpha-value>)",
          4: "hsl(var(--agent-4) / <alpha-value>)",
          5: "hsl(var(--agent-5) / <alpha-value>)",
          6: "hsl(var(--agent-6) / <alpha-value>)",
        },
      },
      spacing: {
        inline: "var(--space-inline)",
        control: "var(--space-control)",
        card: "var(--space-card)",
        section: "var(--space-section)",
        page: "var(--space-page)",
      },
      borderRadius: {
        "2xl": "calc(var(--radius) + 8px)",
        xl: "calc(var(--radius) + 4px)",
        lg: "var(--radius)",
        md: "calc(var(--radius) - 2px)",
        sm: "calc(var(--radius) - 4px)",
      },
      fontFamily: {
        sans: ["var(--font-sans)"],
        mono: ["var(--font-mono)"],
      },
      /* 语义字号：页面标题 / 副标题 / 区块标题 / 正文 / 辅助文字 / 数据文本 / 标签 */
      fontSize: {
        "page-title": ["22px", { lineHeight: "2rem", letterSpacing: "-0.02em", fontWeight: "600" }],
        "page-desc": ["13px", { lineHeight: "1.5rem" }],
        "section-title": ["15px", { lineHeight: "1.5rem", letterSpacing: "-0.02em", fontWeight: "600" }],
        "block-title": ["13px", { lineHeight: "1.25rem", letterSpacing: "-0.02em", fontWeight: "600" }],
        body: ["13px", { lineHeight: "1.5rem" }],
        caption: ["12px", { lineHeight: "1.25rem" }],
        meta: ["11px", { lineHeight: "1rem" }],
        eyebrow: ["10px", { lineHeight: "1rem", letterSpacing: "0.12em", fontWeight: "500" }],
        data: ["13px", { lineHeight: "1.25rem" }],
      },
      boxShadow: {
        card: "0 1px 2px 0 rgb(0 0 0 / 0.05)",
        "card-hover": "0 4px 12px -4px rgb(0 0 0 / 0.12)",
        pop: "0 16px 36px -12px rgb(0 0 0 / 0.20), 0 4px 12px -4px rgb(0 0 0 / 0.08)",
        float: "0 8px 24px -8px rgb(0 0 0 / 0.16), 0 2px 6px -2px rgb(0 0 0 / 0.06)",
      },
      keyframes: {
        "overlay-in": {
          from: { opacity: "0" },
          to: { opacity: "1" },
        },
        "dialog-in": {
          from: { opacity: "0", transform: "translate(-50%, -48%) scale(0.98)" },
          to: { opacity: "1", transform: "translate(-50%, -50%) scale(1)" },
        },
        "dialog-out": {
          from: { opacity: "1", transform: "translate(-50%, -50%) scale(1)" },
          to: { opacity: "0", transform: "translate(-50%, -48%) scale(0.98)" },
        },
        "fade-in": {
          from: { opacity: "0", transform: "translateY(4px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "slide-in-right": {
          from: { opacity: "0", transform: "translateX(12px)" },
          to: { opacity: "1", transform: "translateX(0)" },
        },
      },
      animation: {
        "overlay-in": "overlay-in 160ms ease-out",
        "dialog-in": "dialog-in 180ms cubic-bezier(0.16, 1, 0.3, 1)",
        "dialog-out": "dialog-out 140ms ease-in",
        "fade-in": "fade-in 220ms cubic-bezier(0.16, 1, 0.3, 1)",
        "slide-in-right": "slide-in-right 200ms cubic-bezier(0.16, 1, 0.3, 1)",
      },
    },
  },
  plugins: [],
};
