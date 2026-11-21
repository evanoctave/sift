import path from "node:path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Pin the workspace root to this app (there are other lockfiles higher up on some machines).
  outputFileTracingRoot: path.join(__dirname),
};

export default nextConfig;
