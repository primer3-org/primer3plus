// Part of "npm run build": copies files into dist that no page links to,
// so Parcel leaves them out of the build. robots.txt names the sitemap.
import fs from "node:fs";

const STATIC_FILES = ["robots.txt", "sitemap.xml"];

for (const name of STATIC_FILES) {
  fs.copyFileSync("src/" + name, "dist/" + name);
  console.log("Copied src/" + name + " to dist/");
}
