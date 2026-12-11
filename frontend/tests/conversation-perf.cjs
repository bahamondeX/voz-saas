const { chromium } = require(process.env.VOZ_PLAYWRIGHT_PATH || 'playwright-core');
const { strict: assert } = require('node:assert');
const { writeFileSync } = require('node:fs');

const candidates = { baseline: process.env.VOZ_BASELINE || 'http://127.0.0.1:3048', preview: process.env.VOZ_BROWSER_BASE || 'http://127.0.0.1:3047' };
for (const url of Object.values(candidates)) assert.equal(new URL(url).hostname, '127.0.0.1');

async function frames(page, motion) {
  return page.evaluate(async (movement) => {
    const times = [];
    let previous;
    if (movement === 'open') {
      const button = [...document.querySelectorAll('button')].find(el => el.textContent.trim() === 'Abrir Studio');
      if (!(button instanceof HTMLButtonElement)) throw new Error('Open Studio unavailable');
      button.click();
    }
    return new Promise(resolve => {
      function tick(now) {
        if (previous !== undefined) times.push(now-previous);
        previous = now;
        if (movement === 'scroll') scrollTo(0, times.length * 12);
        if (times.length === 32) {
          times.sort((a,b)=>a-b);
          resolve({median_ms:+times[16].toFixed(1),p95_ms:+times[30].toFixed(1)});
        } else requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    });
  }, motion);
}

(async () => {
  const browser=await chromium.launch({headless:true, executablePath:process.env.VOZ_CHROME_BINARY,args:['--no-first-run','--disable-background-networking']});
  const results=[];
  try {
    for (const [version,url] of Object.entries(candidates)) {
      for (const width of [1440,390]) {
        for (let run=0;run<3;run++) {
          const ctx=await browser.newContext({viewport:{width,height:width===390?844:940}});
          await ctx.route('**/*',route=>route.request().url().startsWith(url+'/')?route.continue():route.abort());
          const page=await ctx.newPage();
          await page.addInitScript(() => {
            localStorage.setItem('voz:locale','es');
            window.vozPerf={lcp:0,cls:0};
            new PerformanceObserver(list=>{
              for (const entry of list.getEntries()) window.vozPerf.lcp=entry.startTime;
            }).observe({type:'largest-contentful-paint',buffered:true});
            new PerformanceObserver(list=>{
              for (const entry of list.getEntries()) if (!entry.hadRecentInput) window.vozPerf.cls+=entry.value;
            }).observe({type:'layout-shift',buffered:true});
          });
          await page.goto(url,{waitUntil:'networkidle'});
          const stats=await page.evaluate(() => ({
            lcp_ms:Math.round(window.vozPerf.lcp),
            cls:+window.vozPerf.cls.toFixed(3),
            js_kib:Math.round(performance.getEntriesByType('resource').filter(x=>x.name.split('?')[0].endsWith('.js')).reduce((sum,x)=>sum+x.transferSize,0)/1024),
          }));
          const scroll=await frames(page,'scroll');
          let transition;
          if (version==='preview' && run===0) {
            await page.goto(url+'/studio-preview',{waitUntil:'networkidle'});
            for (const text of ['Agenda citas de mantenimiento','Deriva a recepción','Consulta los horarios']) {
              const entry=page.getByRole('textbox',{name:'Tu respuesta'});
              await entry.fill(text);
              await entry.press('Enter');
              await page.getByRole('button',{name:'Cancelar',exact:true}).waitFor({state:'hidden'});
            }
            transition=await frames(page,'open');
          }
          results.push({version,width,run:run+1,...stats,scroll,transition});
          await ctx.close();
        }
      }
    }
    const output=JSON.stringify(results,null,2);
    if (process.env.VOZ_PERF_EVIDENCE) writeFileSync(process.env.VOZ_PERF_EVIDENCE,output+'\n');
    console.log(output);
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
