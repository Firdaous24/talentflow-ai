// Rewrites physical CSS properties as logical ones, so that every page also works right to
// left (design §7.4: "les styles existants sont migrés par un script"). Left to right, the
// result is identical. Usage: node scripts/logical-css.mjs [--check]
// With --check, nothing is written and the exit code is 1 if a physical property remains.
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const root = new URL("../src", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
const RULES = [
  [/\b(margin|padding)-left\b/g, "$1-inline-start"],
  [/\b(margin|padding)-right\b/g, "$1-inline-end"],
  [/\bborder-left\b/g, "border-inline-start"],
  [/\bborder-right\b/g, "border-inline-end"],
  [/\bborder-top-left-radius\b/g, "border-start-start-radius"],
  [/\bborder-top-right-radius\b/g, "border-start-end-radius"],
  [/\bborder-bottom-left-radius\b/g, "border-end-start-radius"],
  [/\bborder-bottom-right-radius\b/g, "border-end-end-radius"],
  [/^(\s*)left:/gm, "$1inset-inline-start:"],
  [/^(\s*)right:/gm, "$1inset-inline-end:"],
  [/\btext-align:\s*left\b/g, "text-align: start"],
  [/\btext-align:\s*right\b/g, "text-align: end"],
  [/\bfloat:\s*left\b/g, "float: inline-start"],
  [/\bfloat:\s*right\b/g, "float: inline-end"],
];
const PHYSICAL = /\b(margin|padding|border)-(left|right)\b|^\s*(left|right):|text-align:\s*(left|right)\b|float:\s*(left|right)\b|border-(top|bottom)-(left|right)-radius/m;

function files(directory) {
  return readdirSync(directory).flatMap((name) => {
    const path = join(directory, name);
    return statSync(path).isDirectory() ? files(path) : path.endsWith(".css") ? [path] : [];
  });
}

const check = process.argv.includes("--check");
let changed = 0;
const remaining = [];
for (const file of files(root)) {
  const source = readFileSync(file, "utf8");
  const next = RULES.reduce((text, [pattern, replacement]) => text.replace(pattern, replacement), source);
  if (PHYSICAL.test(next)) remaining.push(file);
  if (next !== source) {
    changed += 1;
    if (!check) writeFileSync(file, next);
  }
}
if (check) {
  if (changed || remaining.length) {
    console.error(`physical CSS properties left in ${changed || remaining.length} file(s)`);
    process.exit(1);
  }
  console.log("logical CSS only");
} else {
  console.log(`${changed} file(s) rewritten with logical properties`);
}
