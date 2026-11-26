// Built Vue preview with first-party proxies to FastAPI and the optional Nitro auth server.
import {createServer,request as proxyRequest} from 'node:http';
import {readFile} from 'node:fs/promises';
import {resolve,extname} from 'node:path';
const root=resolve('frontend/.output/public');
const mime={'.html':'text/html; charset=utf-8','.js':'text/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml','.png':'image/png'};
const authPaths=new Set(['/auth/login','/auth/callback','/auth/session','/auth/logout']);
const server=createServer(async(req,res)=>{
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
});
server.on('upgrade', (req, socket, head) => {
  const url=new URL(req.url,'http://localhost:3000');
  if (!url.pathname.startsWith('/api/v1/agent/preview/stream/')) {
    socket.end('HTTP/1.1 404 Not Found\r\nConnection: close\r\n\r\n');
    return;
  }
  const upstream=proxyRequest({hostname:'127.0.0.1',port:8000,path:url.pathname+url.search,method:'GET',headers:req.headers});
  upstream.on('upgrade',(response, backend, backendHead)=>{
    const headerLines=[];
    for(let i=0;i<response.rawHeaders.length;i+=2) headerLines.push(response.rawHeaders[i]+': '+response.rawHeaders[i+1]);
    socket.write('HTTP/1.1 101 Switching Protocols\r\n'+headerLines.join('\r\n')+'\r\n\r\n');
    if(backendHead.length) socket.write(backendHead);
    if(head.length) backend.write(head);
    backend.on('error',()=>socket.destroy());
    socket.on('error',()=>backend.destroy());
    socket.pipe(backend).pipe(socket);
  });
  upstream.on('response',response=>{
    socket.end('HTTP/1.1 '+response.statusCode+' Preview connection refused\r\nConnection: close\r\n\r\n');
    response.resume();
  });
  upstream.on('error',()=>socket.end('HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n'));
  socket.once('close',()=>upstream.destroy());
  upstream.end();
});
server.listen(3000,'127.0.0.1',()=>console.log('Vista local VOZ: http://localhost:3000'));
