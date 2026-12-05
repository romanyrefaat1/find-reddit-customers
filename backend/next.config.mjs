/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  experimental: {
    outputFileTracingIncludes: {
      "/api/research": ["./backend/data/**/*"],
    },
  },
};

export default nextConfig;
