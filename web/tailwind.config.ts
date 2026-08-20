import type { Config } from 'tailwindcss'

export default {
  content: ['./index.html', './src/**/*.{vue,js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: '#111827',
        muted: '#5D6675',
        line: '#D9DEE7',
        canvas: '#F7F9FC',
        sidebar: '#071827',
        primary: '#0B5CFF',
        success: '#159455',
        warning: '#D58A00',
        danger: '#D9363E',
      },
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', 'sans-serif'],
        mono: ['"IBM Plex Mono"', '"SFMono-Regular"', 'Consolas', 'monospace'],
      },
      boxShadow: {
        overlay: '0 16px 40px rgb(7 24 39 / 16%)',
      },
    },
  },
  plugins: [],
} satisfies Config
