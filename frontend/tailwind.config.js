/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: { extend: { colors: { ink: '#201d1c', paper: '#f7f5f2', brand: '#e54646' }, boxShadow: { card: '0 10px 35px rgba(38, 30, 26, .06)' } } },
  plugins: [],
}
