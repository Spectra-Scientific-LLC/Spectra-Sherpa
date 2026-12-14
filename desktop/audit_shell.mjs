import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { listPackage, extractFile, statFile } from "./electron/node_modules/@electron/asar/lib/asar.js";

const source = fileURLToPath(new URL("./electron/", import.meta.url));
const archive = path.join(process.argv[2], "app.asar");
const allowed = [
  ".gitignore", "README.md", "assets/documentation.json", "assets/logo.ico", "assets/logo.png",
  "backend.cjs", "chatgpt-plugin.cjs", "credential.cjs", "lifecycle.cjs", "main.cjs",
  "native-actions.cjs", "node_modules/.package-lock.json", "package.json", "preload.cjs", "profile-erase.cjs", "profile-layout.json", "security.cjs",
];
assert.ok(!fs.existsSync(archive + ".unpacked"), "Unexpected unpacked Electron shell");
const files = listPackage(archive).map(name => name.replaceAll("\\", "/").replace(/^\/+/, ""))
  .filter(name => !statFile(archive, name).files);
assert.deepEqual(files.toSorted(), allowed.toSorted(), "Unexpected Electron shell file inventory");
for (const name of files) {
  const actual = extractFile(archive, name);
  const expected = fs.readFileSync(path.join(source, name));
  if (name === "package.json") {
    const manifest = JSON.parse(expected);
    for (const key of ["private", "scripts", "devDependencies", "overrides"]) delete manifest[key];
    assert.deepEqual(JSON.parse(actual), manifest);
  } else {
    assert.ok(actual.equals(expected), `Shell file differs from public build: ${name}`);
  }
}
console.log(files.length);
