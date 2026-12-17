import { copyFile } from "node:fs/promises";

await copyFile("target/wasm32-unknown-unknown/release/miruplex.wasm", "dist/miruplex.wasm");
await copyFile("assets/brand/miruplex-full.png", "dist/miruplex-full.png");
await copyFile("web/index.html", "dist/index.html");
for (const [name,subset] of [["stix-two-math","latin"],["noto-emoji","emoji"]]) {
  const dir="node_modules/@fontsource/"+name;
  await copyFile(dir+"/files/"+name+"-"+subset+"-400-normal.woff2","dist/"+name+".woff2");
  await copyFile(dir+"/LICENSE","dist/"+name+"-LICENSE.txt");
}
await copyFile("assets/presets-LICENSE.txt", "dist/presets-LICENSE.txt");
