import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Builds a small folder with only what the server needs, for a smaller Docker image.
  output: "standalone",
  // Pages are static by default. Parts that need live data opt in, inside <Suspense>.
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
