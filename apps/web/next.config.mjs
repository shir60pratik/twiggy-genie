import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  output: 'standalone',
  // Keep file tracing scoped to this app even when parent folders contain other lockfiles.
  outputFileTracingRoot: __dirname,
  poweredByHeader: false,
};

export default nextConfig;
