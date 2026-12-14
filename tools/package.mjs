import { copyFile } from "node:fs/promises";

await copyFile("target/wasm32-unknown-unknown/release/miruplex.wasm", "dist/miruplex.wasm");
await copyFile("assets/brand/miruplex-full.png", "dist/miruplex-full.png");
await copyFile("web/index.html", "dist/index.html");
