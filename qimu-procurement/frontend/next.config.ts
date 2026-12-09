import type { NextConfig } from "next";

// 后端地址从环境变量读取；浏览器只访问同源的 /api/*，由 Next.js 转发到后端，
// 这样后端设置的 HttpOnly Cookie qm_session 在同源下正常携带。
const backendUrl = (process.env.QM_BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${backendUrl}/api/:path*`,
      },
      { source: "/mcp", destination: `${backendUrl}/mcp` },
    ];
  },
};

export default nextConfig;
