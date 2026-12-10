/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        pipecat: '#3B82F6',
        livekit: '#8B5CF6',
      },
    },
  },
  plugins: [],
};
