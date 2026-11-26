// Built Vue preview with first-party proxies to FastAPI and the optional Nitro auth server.
import {createServer,request as proxyRequest} from 'node:http';
import {readFile} from 'node:fs/promises';
import {resolve,extname} from 'node:path';
const root=resolve('frontend/.output/public');
const mime={'.html':'text/html; charset=utf-8','.js':'text/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml','.png':'image/png'};
const authPaths=new Set(['/auth/login','/auth/callback','/auth/session','/auth/logout']);
createServer(async(req,res)=>{
  const url=new URL(req.url,'http://localhost:3000');
  const auth=authPaths.has(url.pathname);
  if(auth || url.pathname.startsWith('/api/v1/')){
    const port=auth?3001:8000;
    const upstream=proxyRequest({hostname:'127.0.0.1',port,path:url.pathname+url.search,method:req.method,headers:req.headers},r=>{res.writeHead(r.statusCode,r.headers);r.pipe(res);});
    upstream.on('error',()=>{res.writeHead(503,{'Content-Type':'application/json'});res.end(JSON.stringify({detail:auth?'Inicia Nitro en el puerto 3001.':'Inicia la API local en el puerto 8000.'}));});
    req.pipe(upstream);return;
  }
  try{
    let path=decodeURIComponent(url.pathname);
    if(['/', '/panel','/acceder'].includes(path))path=path==='/'?'/index.html':path+'/index.html';
    const file=resolve(root,'.'+path);
    if(!file.startsWith(root+'/'))throw Error();
    const body=await readFile(file);res.writeHead(200,{'Content-Type':mime[extname(file)]||'application/octet-stream','Cache-Control':'no-store'});res.end(body);
  }catch{res.writeHead(404);res.end('Not found');}
}).listen(3000,'127.0.0.1',()=>console.log('Vista local VOZ: http://localhost:3000'));
