/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone',
  reactStrictMode: true,
  transpilePackages: [
    '@openrampkit/core',
    '@openrampkit/client',
    '@openrampkit/web',
    '@openrampkit/react',
    '@openrampkit/server',
    '@openrampkit/wagmi',
    '@openrampkit/solana',
    '@openrampkit/adapter',
    '@openrampkit/adapter-relay',
    '@openrampkit/adapter-lifi',
    '@openrampkit/adapter-mock',
  ],
}

export default nextConfig
