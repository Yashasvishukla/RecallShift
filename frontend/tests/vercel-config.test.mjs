import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import test from "node:test";

const configPath = fileURLToPath(new URL("../next.config.mjs", import.meta.url));
function config(environment = {}) {
  const env = { ...process.env };
  delete env.RECALLSHIFT_API;
  delete env.VERCEL;
  delete env.RECALLSHIFT_STANDALONE;
  Object.assign(env, environment);
  return spawnSync(process.execPath, ["--input-type=module", "-e",
    "const {default:c}=await import(process.argv[1]); console.log(JSON.stringify({rewrite:await c.rewrites(),output:c.output}));",
    configPath], { env, encoding: "utf8" });
}

test("root Vercel service points to the real Next.js workspace", async () => {
  const root = JSON.parse(await readFile(new URL("../../vercel.json", import.meta.url), "utf8"));
  assert.equal(root.services.web.root, "frontend/");
  assert.equal(root.services.web.framework, "nextjs");
  assert.equal(root.rewrites.at(-1).destination.service, "web");
});

test("local and Docker API routing remain unchanged", () => {
  let result = config();
  assert.equal(result.status, 0, result.stderr);
  assert.equal(JSON.parse(result.stdout).rewrite[0].destination, "http://127.0.0.1:8147/:path*");
  result = config({ RECALLSHIFT_API: "http://api:8147", RECALLSHIFT_STANDALONE: "1" });
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(JSON.parse(result.stdout), {
    rewrite: [{ source: "/api/:path*", destination: "http://api:8147/:path*" }],
    output: "standalone",
  });
});

test("hosted build requires HTTPS and a backend URL", () => {
  for (const api of [undefined, "http://api.example.com", "https://localhost:8147", "https://127.0.0.1", "https://user:pass@api.example.com", "https://api.example.com?key=x"]) {
    const env = { VERCEL: "1" };
    if (api !== undefined) env.RECALLSHIFT_API = api;
    const result = config(env);
    assert.notEqual(result.status, 0, api);
    assert.match(result.stderr, /RECALLSHIFT_API/);
  }
  const result = config({ VERCEL: "1", RECALLSHIFT_API: "https://api.example.com/" });
  assert.equal(result.status, 0, result.stderr);
  assert.equal(JSON.parse(result.stdout).rewrite[0].destination, "https://api.example.com/:path*");
});
