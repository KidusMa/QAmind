import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  reactCompiler: true,
  // The browser only talks to this server, so the session cookie stays first-party.
  // Read at build time: the Docker image is built with API_URL=http://api:8000.
  rewrites: async () => [
    { source: "/api/:path*", destination: `${process.env.API_URL ?? "http://localhost:8000"}/api/:path*` },
  ],
  experimental: {
    // Both also apply to the rewrite above. The defaults, 10 MB and 30 seconds, would cut off large
    // uploads and slow model answers. The API enforces the real upload limit.
    proxyClientMaxBodySize: "100mb",
    proxyTimeout: 180_000,
  },
  turbopack: {
    rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } },
  },
};

export default nextConfig;
