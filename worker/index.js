const headers={
  'X-Content-Type-Options':'nosniff',
  'Referrer-Policy':'strict-origin-when-cross-origin',
  'Permissions-Policy':'camera=(), microphone=(self), geolocation=()',
  'Content-Security-Policy':"default-src 'self'; script-src 'self' 'unsafe-inline'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; media-src 'self' blob: https://storage.googleapis.com https://*.elevenlabs.io; connect-src 'self' https://api.elevenlabs.io; frame-ancestors 'self'; base-uri 'self'; form-action 'self'",
};
function headersFor(url) {
  return {...headers, 'Content-Security-Policy': headers['Content-Security-Policy'].replace("connect-src 'self'", "connect-src 'self' " + (url.protocol==='https:'?'wss://':'ws://') + url.host)};
}
const authPaths=new Set(['/auth/login','/auth/callback','/auth/session','/auth/logout']);
export default {
  async fetch(request, env) {
    const url=new URL(request.url);
    const headers=headersFor(url);
    if(['/', '/guia', '/guia/'].includes(url.pathname)) headers.Link='</llms.txt>; rel="describedby"';
    if(url.protocol==='https:') headers['Strict-Transport-Security']='max-age=31536000';
    if(/^\/(?:panel|acceder|auth|api|studio-preview)(?:[/.]|$)/.test(url.pathname)) headers['X-Robots-Tag']='noindex, nofollow';
    if(url.pathname.startsWith('/api/v1/') || authPaths.has(url.pathname)) {
      let target;
      try {
        target=new URL(env.VOZ_API_ORIGIN);
        if(target.protocol!=='https:' || target.username || target.password || target.pathname!=='/' || target.search || target.hash) throw Error();
      } catch {
        return Response.json({detail:'Estamos preparando tu espacio. El servicio de VOZ aún no está activado.'},{status:503,headers:{...headers,'Cache-Control':'no-store'}});
      }
      const upstream=new URL(url.pathname+url.search,target.origin);
      const h=new Headers(request.headers);
      for(const key of ['host','authorization','cf-access-client-id','cf-access-client-secret','x-forwarded-for','x-real-ip','x-voz-proxy-secret']) h.delete(key);
      // Stable client identity for the private API's rate limiter; not caller-supplied.
      h.set('X-VOZ-Client-IP',request.headers.get('CF-Connecting-IP')||'unknown');
      if(env.VOZ_PROXY_SECRET) h.set('X-VOZ-Proxy-Secret',env.VOZ_PROXY_SECRET);
      try {
        const response=await fetch(upstream,{method:request.method,headers:h,body:['GET','HEAD'].includes(request.method)?undefined:request.body,redirect:'manual'});
        if(response.status===101) return response;
        const rh=new Headers(response.headers);
        for(const [key,value] of Object.entries(headers)) rh.set(key,value);
        rh.set('Cache-Control','no-store');
        rh.set('Referrer-Policy','no-referrer');
        return new Response(response.body,{status:response.status,headers:rh});
      } catch {
        return Response.json({detail:'El servicio no está disponible. Inténtalo en unos minutos.'},{status:502,headers:{...headers,'Cache-Control':'no-store'}});
      }
    }
    if(!['GET','HEAD'].includes(request.method)) return new Response('Method not allowed',{status:405,headers});
    let pathname;
    try{pathname=decodeURIComponent(url.pathname);}catch{return new Response('Bad request',{status:400});}
    const key=pathname.endsWith('/')?pathname+'index.html':pathname;
    const asset=assets[key]||assets[pathname+'/index.html']||(['/', '/panel','/acceder'].includes(pathname)?assets['/index.html']:null);
    if(!asset) return new Response('Not found',{status:404,headers});
    const data=Uint8Array.from(atob(asset.body),c=>c.charCodeAt(0));
    return new Response(request.method==='HEAD'?null:data,{headers:{...headers,'Content-Type':asset.type,'Cache-Control':pathname.startsWith('/_nuxt/')?'public, max-age=31536000, immutable':'no-cache'}});
  }
};
