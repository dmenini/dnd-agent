import vue from '@vitejs/plugin-vue';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    environment: 'happy-dom',
    // Node's native Web Storage API shadows happy-dom's localStorage mocks, so disable it in the workers.
    execArgv: ['--no-experimental-webstorage'],
    clearMocks: true,
    restoreMocks: true,
    // Vitest blanks CSS files by default; theme.ts reads tokens.css as raw text.
    css: { include: [/tokens\.css/] },
    setupFiles: 'test/vitest/setup-file.ts',
    include: ['test/vitest/__tests__/**/*.{test,spec}.ts'],
    coverage: {
      provider: 'v8',
      reporter: ['cobertura', 'text'],
      reportsDirectory: './coverage',
      include: ['src/**/*.{js,ts,vue}'],
      exclude: ['src/**/*.d.ts', 'src/protocol/protocol.ts']
    }
  },
  plugins: [
    // vue plugin resolves a different `vite` than vitest/config does; erase to `any` to bridge it.
    /* eslint-disable @typescript-eslint/no-explicit-any */
    vue() as any
    /* eslint-enable @typescript-eslint/no-explicit-any */
  ]
});
