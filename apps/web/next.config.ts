import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Phase 1 dashboard always fetches live API data.
  cacheComponents: false,
  turbopack: {
    root: __dirname,
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
