import type { Config } from 'tailwindcss';

const config: Config = {
  content: ['./src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        cream: {
          50: '#FFFBF5',
          100: '#FFF8F0',
          200: '#FDF0E2',
          300: '#F8E3CC',
          400: '#EFCFAE',
        },
        ink: {
          50: '#F7F6F3',
          100: '#EFEDE8',
          200: '#E0DCD4',
          300: '#C7C1B6',
          400: '#9E978A',
          500: '#777063',
          600: '#5A544A',
          700: '#403B34',
          800: '#2E2A25',
          900: '#211E1A',
          950: '#151310',
        },
        brand: {
          50: '#FFF4EB',
          100: '#FFE6D2',
          200: '#FFC9A3',
          300: '#FFA66B',
          400: '#FF8240',
          500: '#F96A1B',
          600: '#E4550D',
          700: '#BC420C',
          800: '#953611',
          900: '#782F12',
        },
        sage: {
          50: '#F1F7F1',
          100: '#DFEEDF',
          200: '#C1DEC3',
          300: '#96C59B',
          400: '#68A670',
          500: '#478A50',
          600: '#356E3D',
          700: '#2B5732',
          800: '#25462B',
          900: '#1F3A25',
        },
        berry: {
          50: '#FDF2F2',
          100: '#FBE3E3',
          200: '#F7CACA',
          500: '#D9534F',
          600: '#C0392B',
          700: '#9E2B20',
        },
      },
      fontFamily: {
        sans: [
          '"Plus Jakarta Sans"',
          'ui-sans-serif',
          'system-ui',
          '-apple-system',
          '"Segoe UI"',
          'Roboto',
          '"Helvetica Neue"',
          'Arial',
          'sans-serif',
        ],
        display: [
          '"Plus Jakarta Sans"',
          'ui-sans-serif',
          'system-ui',
          '-apple-system',
          '"Segoe UI"',
          'Roboto',
          'sans-serif',
        ],
      },
      boxShadow: {
        soft: '0 1px 2px rgba(33, 30, 26, 0.04), 0 10px 30px -14px rgba(33, 30, 26, 0.14)',
        lift: '0 2px 4px rgba(33, 30, 26, 0.05), 0 18px 44px -16px rgba(33, 30, 26, 0.22)',
        glow: '0 10px 30px -10px rgba(249, 106, 27, 0.55)',
        inset: 'inset 0 1px 0 rgba(255, 255, 255, 0.6)',
        pop: '0 24px 60px -20px rgba(21, 19, 16, 0.35), 0 2px 6px rgba(21, 19, 16, 0.08)',
      },
      borderRadius: {
        '4xl': '2rem',
      },
      keyframes: {
        'fade-up': {
          '0%': { opacity: '0', transform: 'translateY(6px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'pulse-soft': {
          '0%, 100%': { opacity: '1' },
          '50%': { opacity: '0.55' },
        },
        shimmer: {
          '0%': { backgroundPosition: '200% 0' },
          '100%': { backgroundPosition: '-200% 0' },
        },
        float: {
          '0%, 100%': { transform: 'translateY(0)' },
          '50%': { transform: 'translateY(-6px)' },
        },
      },
      animation: {
        'fade-up': 'fade-up 0.28s ease-out both',
        'pulse-soft': 'pulse-soft 1.6s ease-in-out infinite',
        shimmer: 'shimmer 1.6s linear infinite',
        float: 'float 5s ease-in-out infinite',
      },
    },
  },
  plugins: [],
};

export default config;
