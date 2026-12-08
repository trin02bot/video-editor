/** @type {import('next').NextConfig} */
const BASE = "/studio";            // served at tubbsmarketing.com/studio; keep in step with lib/base.ts
const nextConfig = {
  reactStrictMode: true,
  basePath: BASE,
  async redirects() {
    // links made before the move (shared review links, bookmarks, old emails) still land in the right place
    return [
      { source: "/", destination: BASE, basePath: false, permanent: false },
      { source: "/:path((?!studio(?:/|$)).*)", destination: `${BASE}/:path`, basePath: false, permanent: false },
    ];
  },
};
export default nextConfig;
