import { build } from "esbuild";
import { copyFile, mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const source = fileURLToPath(new URL(".", import.meta.url));
export async function buildGlasswork(outputDir) {
  await mkdir(outputDir, { recursive: true });
  await build({
    entryPoints: [resolve(source, "client.js")],
    outfile: resolve(outputDir, "glasswork.js"),
    target: ["chrome110", "safari16"], format: "iife", bundle: true, minify: true,
    banner: { js: "/*! Glasswork v1.1.0 · Copyright (c) 2026 Kubai087 · MIT, see glasswork-LICENSE.txt */" },
  });
  await copyFile(resolve(source, "material.css"), resolve(outputDir, "glasswork.css"));
  await copyFile(resolve(source, "LICENSE.txt"), resolve(outputDir, "glasswork-LICENSE.txt"));
}
