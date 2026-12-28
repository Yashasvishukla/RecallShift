const vercel = process.env.VERCEL === "1";
const configuredApi = process.env.RECALLSHIFT_API?.trim();

if (vercel && !configuredApi) {
  throw new Error("Set RECALLSHIFT_API in Vercel to the HTTPS URL of the deployed RecallShift backend.");
}

const url = new URL(configuredApi || "http://127.0.0.1:8147");
if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || url.search || url.hash) {
  throw new Error("RECALLSHIFT_API must be an HTTP(S) base URL without credentials, query parameters or fragments.");
}

if (vercel && (url.protocol !== "https:" || ["localhost", "127.0.0.1", "[::1]", "0.0.0.0"].includes(url.hostname))) {
  throw new Error("RECALLSHIFT_API must be a publicly reachable HTTPS backend URL for Vercel.");
}
const api = url.href.replace(/\/+$/, "");

export default {
  output: process.env.RECALLSHIFT_STANDALONE === "1" ? "standalone" : undefined,
  // A comparison can read several batches of long source material before returning the table.
  experimental: { proxyTimeout: 360_000 },
  async rewrites() {
    return [{ source: "/api/:path*", destination: api + "/:path*" }];
  },
};
