import type { NextConfig } from "next";

/**
 * Static export served by FastAPI at /app (see app.py), so the dashboard
 * needs no Node server in production. API calls go to the same origin;
 * in `next dev` set NEXT_PUBLIC_API_BASE=http://127.0.0.1:8000.
 */
const nextConfig: NextConfig = {
  output: "export",
  basePath: "/app",
  trailingSlash: true,
  images: { unoptimized: true },
  reactStrictMode: true,
};

export default nextConfig;
