/** @type {import('tailwindcss').Config} */
const v = (name) => `rgb(var(--ws-${name}) / <alpha-value>)`;
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        ink: v('ink'),
        panel: v('panel'),
        panel2: v('panel2'),
        edge: v('edge'),
        tx: v('tx'),
        tx2: v('tx2'),
        tx3: v('tx3'),
        cyber: v('cyber'),
        ember: v('ember'),
        mint: v('mint'),
        ok: v('ok'),
        bad: v('bad'),
        warn: v('warn'),
        royal: v('royal'),
      },
      fontFamily: {
        sans: ['Inter', 'ui-sans-system', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      boxShadow: {
        glow: '0 0 24px rgb(var(--ws-cyber) / 0.25)',
        card: 'var(--ws-shadow)',
      },
    },
  },
  plugins: [],
};
