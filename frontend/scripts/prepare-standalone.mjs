import { cpSync, readFileSync, writeFileSync } from "node:fs";
cpSync("public", ".next/standalone/public", { recursive: true });
cpSync(".next/static", ".next/standalone/.next/static", { recursive: true });

// Invalidate the static offline shell together with its hashed application chunks.
const worker = ".next/standalone/public/sw.js";
writeFileSync(
  worker,
  readFileSync(worker, "utf8").replace(
    "fantasy-public-v2",
    "fantasy-public-" + readFileSync(".next/BUILD_ID", "utf8").trim(),
  ),
);
