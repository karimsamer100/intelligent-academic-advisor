import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  // Tests talk to a fake server through fetch, like the real build does.
  test: { env: { VITE_USE_MOCK: 'false' } },
});
