import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

const BACKEND_DEV_URL = process.env.BACKEND_DEV_URL ?? "http://localhost:8002";

const turbopack: NextConfig["turbopack"] = {
  rules: {
    "*.css": {
      loaders: ["@tailwindcss/turbopack"],
      as: "*.css",
    },
  },
};

/** Static export for builds; `next dev` proxies /api/* to the local backend instead. */
export default function config(phase: string): NextConfig {
  if (phase === PHASE_DEVELOPMENT_SERVER) {
    return {
      turbopack,
      async rewrites() {
        return [{ source: "/api/:path*", destination: `${BACKEND_DEV_URL}/api/:path*` }];
      },
    };
  }
  return { output: "export", images: { unoptimized: true }, turbopack };
}
