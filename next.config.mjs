/** @type {import('next').NextConfig} */
const nextConfig = {
  devIndicators: false,
  async rewrites() {
    return [
      {
        source: "/api/planner/:path*",
        destination: "http://127.0.0.1:8000/api/planner/:path*",
      },
    ];
  },
  images: {
    unoptimized: true,
  },
};

export default nextConfig;
