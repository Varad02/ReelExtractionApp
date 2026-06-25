/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx}",
    "./components/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        bg:      "#080808",
        surface: "#111111",
        border:  "#1f1f1f",
        muted:   "#3a3a3a",
        dim:     "#888888",
        text:    "#f0ede8",
        amber:   "#E8A020",
      },
      fontFamily: {
        sans:  ["var(--font-syne)", "sans-serif"],
        mono:  ["var(--font-dm-mono)", "monospace"],
      },
    },
  },
  plugins: [],
}
