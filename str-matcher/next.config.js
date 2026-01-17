/** @type {import('next').NextConfig} */
const nextConfig = {
  // output: 'standalone', // Disabled: npm start doesn't work with standalone

  // Optimize file watching to prevent unnecessary restarts
  webpack: (config, { dev, isServer }) => {
    if (dev) {
      // Reduce file watching overhead
      config.watchOptions = {
        poll: 1000,
        aggregateTimeout: 300,
        ignored: [
          '**/node_modules/**',
          '**/.git/**',
          '**/.next/**',
          '**/coverage/**',
          '**/dist/**',
          '**/build/**',
          '**/*.log',
          '**/*.csv',
          '**/tmp/**',
          '**/temp/**',
          '**/*.backup',
          '**/*.bak',
          '**/*.old'
        ]
      };
    }

    return config;
  },

  // Disable experimental features that might cause instability
  experimental: {
    // workerThreads: false,
    // webpackBuildWorker: false
  },

  // Optimize TypeScript checking
  typescript: {
    ignoreBuildErrors: false,
  },

  // Optimize ESLint
  eslint: {
    ignoreDuringBuilds: false,
    dirs: ['src']
  },

  async rewrites() {
    const backendUrl = process.env.BACKEND_API_URL || 'http://localhost:9005';
    const haploUrl = process.env.HAPLO_API_URL || 'http://localhost:9003';

    return [
      // Haplo service endpoints (port 9003)
      {
        source: '/api/check-subclade',
        destination: `${haploUrl}/api/check-subclade`,
      },
      {
        source: '/api/batch-check-subclades',
        destination: `${haploUrl}/api/batch-check-subclades`,
      },
      {
        source: '/api/haplogroup-path/:path*',
        destination: `${haploUrl}/api/haplogroup-path/:path*`,
      },
      // All other API requests go to backend (port 9005)
      {
        source: '/api/:path*',
        destination: `${backendUrl}/api/:path*`,
      },
    ]
  }
};

module.exports = nextConfig;