import type { NextConfig } from "next";
import { apiRewrites } from "./lib/api-proxy.ts";

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
  rewrites: async () => apiRewrites(process.env.BACKEND_ORIGIN),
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
