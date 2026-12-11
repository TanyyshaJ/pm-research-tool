/** @type {import('next').NextConfig} */
const nextConfig = {
  // Proxy /api to the FastAPI backend (API_URL when hosted) so the browser talks to one origin.
  async rewrites() {
    const target = (process.env.API_URL || "http://localhost:8000").replace(/\/+$/, "");
    return [{ source: "/api/:path*", destination: `${target}/api/:path*` }];
  },
};
export default nextConfig;
