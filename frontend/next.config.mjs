const nextConfig = {
  distDir: process.env.SOULCOMPOSER_GEMINI_DEV === '1' ? '.next-gemini' : '.next',
  output: "standalone",
  reactStrictMode: true,
  experimental: { proxyTimeout: 120000 },
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:path*", headers: [{ key: "Permissions-Policy", value: "camera=(), microphone=(self)" }] }];
  },
  async rewrites() {
    const backend = process.env.API_INTERNAL_URL || "http://127.0.0.1:8000";
    return [
      { source: "/api/v1/:path*", destination: `${backend}/api/v1/:path*` },
      { source: "/media/:path*", destination: `${backend}/media/:path*` }
    ];
  }
};
export default nextConfig;
