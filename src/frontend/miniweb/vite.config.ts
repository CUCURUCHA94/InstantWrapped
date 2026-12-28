import { defineConfig } from "vite";

export default defineConfig({
  base: "/miniweb/",
  build: {
    outDir: "dist",
    emptyOutDir: true,
    sourcemap: false,
  },
});
