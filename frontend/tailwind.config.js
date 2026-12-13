export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      backgroundImage: {
        ig: "linear-gradient(45deg,#f9a825 0%,#f4511e 30%,#d81b60 60%,#8e24aa 100%)",
      },
      keyframes: {
        pop: { "0%": { transform: "scale(.6)", opacity: "0" }, "40%": { transform: "scale(1.25)", opacity: "1" }, "100%": { transform: "scale(1)", opacity: "1" } },
        heart: { "0%": { transform: "scale(0)", opacity: "0" }, "20%": { transform: "scale(1.2)", opacity: "1" }, "70%": { transform: "scale(1)", opacity: "1" }, "100%": { transform: "scale(1.1)", opacity: "0" } },
        rise: { "0%": { transform: "translateY(12px)", opacity: "0" }, "100%": { transform: "translateY(0)", opacity: "1" } },
        shimmer: { "100%": { transform: "translateX(100%)" } },
      },
      animation: { pop: "pop .35s ease-out", heart: "heart .9s ease-out forwards", rise: "rise .4s ease-out both" },
    },
  },
  plugins: [],
};
