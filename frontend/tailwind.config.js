/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: {
          950: '#07090c',
          900: '#0b0d11',
          850: '#0f1217',
          800: '#12161c',
          750: '#171c24',
          700: '#1d232d',
          600: '#2a323f',
          500: '#3b4554',
        },
        ember: {
          DEFAULT: '#ff6b2c',
          soft: '#ff8a54',
          deep: '#b4441a',
        },
        amberrisk: {
          DEFAULT: '#ffb020',
          soft: '#ffc95c',
          deep: '#8a5d0a',
        },
        forest: {
          DEFAULT: '#2f9e6e',
          soft: '#4cc08c',
          deep: '#145239',
        },
        tactical: {
          DEFAULT: '#38bdf8',
          soft: '#7dd3fc',
          deep: '#0c4a6e',
        },
        neutralzone: {
          DEFAULT: '#4b5563',
          soft: '#6b7280',
        },
      },
      fontFamily: {
        sans: [
          'Inter',
          'ui-sans-serif',
          'system-ui',
          '-apple-system',
          'Segoe UI',
          'Roboto',
          'Helvetica Neue',
          'sans-serif',
        ],
        mono: [
          'JetBrains Mono',
          'ui-monospace',
          'SFMono-Regular',
          'Menlo',
          'Consolas',
          'monospace',
        ],
      },
      boxShadow: {
        panel: '0 1px 0 0 rgba(255,255,255,0.03) inset, 0 12px 32px -20px rgba(0,0,0,0.9)',
        glow: '0 0 0 1px rgba(255,107,44,0.35), 0 0 24px -8px rgba(255,107,44,0.45)',
      },
      keyframes: {
        'pulse-line': {
          '0%, 100%': { opacity: '0.45' },
          '50%': { opacity: '1' },
        },
        'slide-up': {
          '0%': { opacity: '0', transform: 'translateY(8px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
      },
      animation: {
        'pulse-line': 'pulse-line 2.4s ease-in-out infinite',
        'slide-up': 'slide-up 0.35s ease-out',
      },
    },
  },
  plugins: [],
};
