import type { NextConfig } from "next";

import { API_POLICY, FILE_POLICY } from "./src/lib/csp";

const nextConfig: NextConfig = {
  // Builds a small folder with only what the server needs, for a smaller Docker image.
  output: "standalone",
  poweredByHeader: false,
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          // We use none of these, so no script may ask for them either.
          { key: "Permissions-Policy", value: "camera=(), geolocation=(), microphone=()" },
          // From the first visit on, the browser uses only HTTPS. Browsers ignore this on plain
          // HTTP, so it changes nothing on your own PC.
          { key: "Strict-Transport-Security", value: "max-age=31536000" },
        ],
      },
      // Pages get their policy in src/proxy.ts, because it is different for every reply.
      {
        source: "/:folder(_next|pdfjs)/(.*)",
        headers: [{ key: "Content-Security-Policy", value: FILE_POLICY }],
      },
      {
        source: "/api/(.*)",
        headers: [{ key: "Content-Security-Policy", value: API_POLICY }],
      },
    ];
  },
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
