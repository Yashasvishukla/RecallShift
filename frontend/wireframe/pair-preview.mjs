/* Export the real pair view with fictional data and no server connection.
   Run npm run build first, then PYTHON=... node wireframe/pair-preview.mjs */
import { build } from "esbuild";
import { execFileSync } from "node:child_process";
import { readFile, readdir, writeFile } from "node:fs/promises";
const fixtures = execFileSync(
  process.env.PYTHON || "python3",
  ["-m", "backend.tests.pair_examples"],
  { cwd: "..", encoding: "utf8" },
);
const js = await build({
  stdin: {
    resolveDir: process.cwd(),
    loader: "tsx",
    contents: `
 import {createRoot} from "react-dom/client";
 import {PairChooser} from "./components/live/design-pair";
 import {Layers3,BookOpen,X} from "lucide-react";
 const {options,results,chunks}=${fixtures};
 function preview([a,b]){
  const data=results[[a.id,b.id].sort().join("-")];
  return data.sources[0].id===a.id?data:{...data,sources:[...data.sources].reverse()};
 }
 function openSource(href){
  const url=new URL(href,"https://example.invalid"),id=url.pathname.split("/")[2];
  const [ordinal,start,end]=(url.searchParams.get("highlight")||"-1-0-0").split("-").map(Number);
  const dialog=document.querySelector("#source");
  dialog.querySelector("h2").textContent=options.find(s=>s.id===id)?.title||"Source";
  const list=dialog.querySelector("ol");list.replaceChildren();
  chunks.filter(c=>c.source_id===id).forEach(c=>{
   const item=document.createElement("li");
   if(c.ordinal===ordinal){
    const mark=document.createElement("mark"),chars=Array.from(c.passage);
    mark.textContent=chars.slice(start,end).join("");
    item.append(chars.slice(0,start).join(""),mark,chars.slice(end).join(""));
   }else item.textContent=c.passage;
   list.append(item)
  });
  dialog.showModal();dialog.querySelector("mark")?.scrollIntoView({block:"center"});
 }
 window.openSource=openSource;
 createRoot(document.querySelector("#root")).render(<div className="live-shell">
  <header className="live-bar"><div className="live-bar-inner" style={{display:"flex",justifyContent:"space-between"}}>
  <div className="live-brand"><span><Layers3 size={22}/></span>RecallShift</div>
  <small>Example designs</small></div></header>
  <main className="live-main"><div className="comparehead"><h1>Compare designs</h1>
  <button className="text-action" onClick={()=>document.querySelector("#about").showModal()}><BookOpen size={16}/> Guide</button></div>
  <PairChooser options={options} initial={options.slice(0,2)} preview={preview}/>
  </main>
  <dialog id="source"><form method="dialog"><button aria-label="Close passage"><X/></button></form><h2/><ol/></dialog>
  <dialog id="about"><form method="dialog"><button aria-label="Close guide"><X/></button></form><h2>Compare a pair</h2>
  <p>Choose any two of the four fictional designs. Expand a technology to check the source passage, then switch to workload or trade-offs.</p>
  <p>Practice hides the answers. Mark difficult decisions for another round.</p>
  <p>This offline example uses the comparison component with sample passages. It does not connect to your library or record reviews.</p></dialog>
 </div>);
 `,
  },
  plugins: [
    {
      name: "preview",
      setup(b) {
        b.onResolve({ filter: /^next\/link$/ }, () => ({
          path: "link",
          namespace: "preview",
        }));
        b.onLoad({ filter: /.*/, namespace: "preview" }, () => ({
          loader: "tsx",
          resolveDir: process.cwd(),
          contents: `export default function Link({href,prefetch,target,...props}){return <a {...props} href="#source" onClick={e=>{e.preventDefault();window.openSource(href)}}/>}`,
        }));
      },
    },
  ],
  jsx: "automatic",
  define: { "process.env.NODE_ENV": '"production"' },
  bundle: true,
  write: false,
  minify: true,
});
const dir = ".next/static/css";
const css = (
  await Promise.all(
    (await readdir(dir))
      .filter((f) => f.endsWith(".css"))
      .map((f) => readFile(dir + "/" + f, "utf8")),
  )
).join("\n");
const extra = `dialog{inset:0;margin:auto;height:fit-content;max-height:85dvh;width:min(92vw,40rem);padding:1.75rem;border-radius:1.5rem;background:white}dialog button{float:right;min-width:44px;min-height:44px}dialog :is(li,p){margin:1rem 0}dialog ol{list-style:decimal;padding-left:1.3rem}dialog mark{background:#ffefaa}.live-shell .live-bar-inner{padding-block:.75rem}.comparehead button{display:flex;align-items:center;gap:.4rem}`;
await writeFile(
  process.argv[2] || "../design/RecallShift.html",
  `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Compare designs · RecallShift</title><style>${css}${extra}</style><body><div id="root"></div><script>${js.outputFiles[0].text.replaceAll("</script", "<\\/script")}</script></body></html>`,
);
