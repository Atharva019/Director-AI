import type { NextConfig } from "next";

// In production the frontend and API live on different hosts, so the rewrite
// target comes from the environment. Locally it falls back to the dev backend.
const API_ORIGIN = process.env.API_PROXY_ORIGIN ?? "http://127.0.0.1:8000";

// Analysis images are served straight from the public storage bucket (R2,
// Supabase, B2 — whichever the backend is configured for). Set this to its
// public hostname, e.g. pub-xxxx.r2.dev, or your own CDN domain.
const IMAGE_HOSTNAME = process.env.NEXT_PUBLIC_IMAGE_HOSTNAME;

const nextConfig: NextConfig = {
  // A local dev server and a production preview must not overwrite each other's chunks.
  distDir: process.env.NODE_ENV === "development" ? ".next-dev" : ".next",
  // Keep the proxy open through image storage and the API's 90s vision deadline.
  experimental: { proxyTimeout: 150_000 },
  async rewrites() {
    return [
      {
        source: "/api/v1/:path*",
        destination: `${API_ORIGIN}/api/v1/:path*`,
      },
      // In dev (no S3 configured), the backend's LocalStorageService saves
      // images locally and returns /uploads/... paths. Proxy those through
      // so thumbnails load correctly in the browser.
      {
        source: "/uploads/:path*",
        destination: `${API_ORIGIN}/uploads/:path*`,
      },
    ];
  },
  images: {
    remotePatterns: [
      ...(IMAGE_HOSTNAME
        ? [{ protocol: "https" as const, hostname: IMAGE_HOSTNAME }]
        : []),
      {
        protocol: "https" as const,
        hostname: "lh3.googleusercontent.com",
      },
      {
        protocol: "https" as const,
        hostname: "firebasestorage.googleapis.com",
      },
    ],
  },
};

export default nextConfig;
