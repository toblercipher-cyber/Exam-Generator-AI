import type { NextConfig } from "next";

const config: NextConfig = {
  devIndicators: false, // The dev badge covers the attach button on small screens
  turbopack: { rules: { "*.css": { loaders: ["@tailwindcss/turbopack"] } } },
};

export default config;
