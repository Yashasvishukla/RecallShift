import { build } from "esbuild";
import { readFile, writeFile, mkdir, readdir } from "node:fs/promises";
import { resolve } from "node:path";
const adapter = resolve("wireframe/navigation.tsx");
const js = await build({
  entryPoints: ["wireframe/entry.tsx"],
  bundle: true,
  minify: true,
  write: false,
  jsx: "automatic",
  legalComments: "inline",
  define: { "process.env.NODE_ENV": '"production"' },
  alias: { "next/link": adapter, "next/navigation": adapter },
});
const directory = ".next/static/css";
const styles = await Promise.all(
  (await readdir(directory))
    .filter((file) => file.endsWith(".css"))
    .map((file) => readFile(resolve(directory, file), "utf8")),
);
const html =
  '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Revision</title><style>' +
  styles.join("\n") +
  '</style></head><body><div id="root"></div><noscript>Enable JavaScript to explore the interactive wireframe.</noscript><script>' +
  js.outputFiles[0].text.replaceAll("</script", "<\\/script") +
  "</script></body></html>";
await mkdir("../design", { recursive: true });
await writeFile("../design/technical_knowledge_wireframes.html", html);
