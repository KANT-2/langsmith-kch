// Read the team's JSON schemas; write only frontend/lib/types.ts.
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
const directory = fileURLToPath(new URL("../../docs/schemas/", import.meta.url));
const definitions = new Map();
for (const name of readdirSync(directory).filter((n) => n.endsWith(".schema.json")).sort()) {
  const { $defs, ...root } = JSON.parse(readFileSync(`${directory}/${name}`, "utf8"));
  for (const [key, value] of Object.entries($defs ?? {})) definitions.set(key, value);
  definitions.set(root.title, root);
}
function type(s) {
  if (s.$ref) return s.$ref.split("/").at(-1);
  if (s.enum) return s.enum.map((v) => JSON.stringify(v)).join(" | ");
  if ("const" in s) return JSON.stringify(s.const);
  if (s.anyOf) return s.anyOf.map(type).join(" | ");
  if (s.type === "array") return `(${type(s.items)})[]`;
  if (s.type === "object") return `{\n${Object.entries(s.properties ?? {}).map(([key, value]) =>
    `  ${JSON.stringify(key)}${s.required?.includes(key) ? "" : "?"}: ${type(value)};`).join("\n")}\n}`;
  return ({ string: "string", integer: "number", number: "number", boolean: "boolean", null: "null" })[s.type] ?? "unknown";
}
writeFileSync(new URL("../lib/types.ts", import.meta.url),
  "// Generated from docs/schemas/*.schema.json. Run: node scripts/generate-types.mjs\n" +
  [...definitions].sort(([a], [b]) => a.localeCompare(b)).map(([name, schema]) =>
    `export type ${name} = ${type(schema)};\n`).join("\n"));
