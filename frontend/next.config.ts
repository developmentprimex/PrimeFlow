import type { NextConfig } from "next";

const deploymentId =
  process.env.NEXT_DEPLOYMENT_ID ||
  process.env.GITHUB_SHA ||
  process.env.APP_BUILD_SHA;
const distDir = process.env.NEXT_DIST_DIR || ".next";
const apiOrigin = process.env.NEXT_PUBLIC_API_BASE_URL
  ? new URL(process.env.NEXT_PUBLIC_API_BASE_URL).origin
  : "";
// Knowledge PX MCP runs on this host; some clients (Gemini) look for the
// authorization server metadata here, so serve the API's copy instead of a page.
const oauthMetadataPaths = [
  "/.well-known/oauth-authorization-server",
  "/.well-known/openid-configuration",
];

const nextConfig: NextConfig = {
  distDir,
  ...(process.env.PRIMEFLOW_STANDALONE === "1" ? { output: "standalone" as const } : {}),
  ...(deploymentId ? { deploymentId } : {}),
  async rewrites() {
    return apiOrigin
      ? oauthMetadataPaths.map((source) => ({ source, destination: `${apiOrigin}${source}` }))
      : [];
  },
  typescript: {
    ignoreBuildErrors: true,
  },
  turbopack: {
    root: process.cwd(),
  },
};

export default nextConfig;
