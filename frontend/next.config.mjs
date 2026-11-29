const api = process.env.RECALLSHIFT_API || "http://127.0.0.1:8147";

export default {
  async rewrites() {
    return [{ source: "/api/:path*", destination: api + "/:path*" }];
  },
};
