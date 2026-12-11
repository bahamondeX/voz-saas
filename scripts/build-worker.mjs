import { readdir, readFile, mkdir, writeFile, cp } from 'node:fs/promises';
import path from 'node:path';
const dir = 'frontend/.output/public';
const assets = {};
const mime = {'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.mjs':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.json':'application/json','.svg':'image/svg+xml','.ico':'image/x-icon','.png':'image/png','.woff2':'font/woff2','.m4a':'audio/mp4','.txt':'text/plain; charset=utf-8','.xml':'application/xml; charset=utf-8'};
async function walk(root) {
  for (const item of await readdir(root,{withFileTypes:true})) {
    const file=path.join(root,item.name);
    if(item.isDirectory()) await walk(file);
    else if(!file.endsWith('.map')) {
      const url='/'+path.relative(dir,file).split(path.sep).join('/');
      assets[url]={body:(await readFile(file)).toString('base64'),type:mime[path.extname(file)]||'application/octet-stream'};
    }
  }
}
await walk(dir);
// Ship the checked-in brochures directly from the repository root.
for (const language of ['ES', 'EN']) {
  const name = `VOZ-Technical-Datasheet-${language}.pdf`;
  assets['/' + name] = { body: (await readFile(name)).toString('base64'), type: 'application/pdf' };
}
await mkdir('dist/server',{recursive:true});
const runtime=await readFile('worker/index.js','utf8');
await writeFile('dist/server/index.js','const assets='+JSON.stringify(assets)+';\n'+runtime);
await mkdir('dist/.openai',{recursive:true});
await cp('.openai/hosting.json','dist/.openai/hosting.json');
await writeFile('dist/server/wrangler.json',JSON.stringify({name:'voz-managed',main:'index.js',compatibility_date:'2026-11-12'}));
console.log(`VOZ: ${Object.keys(assets).length} archivos de Vue preparados para Sites.`);
