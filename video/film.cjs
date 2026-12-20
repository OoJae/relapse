// Films the demo page for the video: real page, real numbers. Its CSS animations are stepped one frame at a time, so a slow laptop
// still gives a smooth film.
//   node video/film.cjs CHROME PUPPETEER_CORE PAGE_URL OUT_DIR [shot ...]
const {spawn}=require('child_process'),path=require('path'),fs=require('fs');
const [chrome,core,url,out,...want]=process.argv.slice(2),FPS=30;
const css=`*{caret-color:transparent!important}::-webkit-scrollbar{display:none}body{overflow:hidden}`;

// Each shot: which parts stay on the page, extra style, and what happens at which second.
const only=s=>`body>*{display:none!important}body>section:has(${s}){display:block!important;min-height:720px;padding:0!important}body>section:has(${s}) .in{min-height:720px;display:flex;flex-direction:column;justify-content:center}`;
const dial=n=>`(()=>{const d=document.getElementById('dial');d.value=${n};d.dispatchEvent(new Event('input'))})()`;
const steps=(from,to,at,every)=>Array.from({length:Math.abs(to-from)},(_,i)=>[at+i*every,dial(from+Math.sign(to-from)*(i+1))]);
const pick=name=>`[...document.querySelectorAll('#names button')].find(b=>b.textContent==='${name}').click()`;
// The recorded terminal session, played from one line typed by the person to the next.
const term="#live h2,#live p,#live .row{display:none}#term{height:532px;margin:0;font-size:22px;line-height:1.5;padding:26px 34px;overflow:hidden}body>section:has(#term) .in{justify-content:flex-start!important;padding-top:34px;max-width:1134px}";
const session=(start,stop,secs,css='')=>({keep:'#term',css:term+css,secs,each:f=>`film.seek(Math.min(${start}+${f}/${FPS},${stop}),${start})`,do:[]});
const shots=k=>({
  live_1:session(k.cut(0),k.cut(1),k.cut(1)-k.cut(0)+6.4),
  live_4:session(k.cut(7),k.cut(9),k.cut(9)-k.cut(7)+3),
  car:{keep:'#names',css:'#names{display:none}.ask{font-size:1.45em;grid-template-columns:1fr 1.5fr}.ask *{font-size:inherit!important}',secs:0,do:[[0,pick('Rental car')]]},
  knob:{keep:'.amp',css:'.top,.presets,.first{display:none!important}',secs:17,
    do:[...steps(k.zero,k.down,2.2,.24),...steps(k.down,k.up,8.2,.2)]},
  ask:{keep:'.amp',css:'.top,.presets{display:none!important}',secs:12,do:[[2.2,"document.getElementById('sw').click()"]]},
  question:{keep:'#names',css:'#names{display:none}.ask{font-size:1.45em;grid-template-columns:1fr 1.5fr}.ask *{font-size:inherit!important}',secs:8,
    do:[[0,`document.getElementById('sw').click();${pick('Rental car')}`],[4.5,"document.querySelectorAll('#yn button')[1].click()"]]},
  cover:{keep:'.amp',size:[1000,420],css:'.top,.presets,.first,.ends,#dial{display:none!important}body>section:has(.amp) .in{min-height:420px;padding:0 44px}body>section:has(.amp){min-height:420px}',secs:0,
    do:[[0,dial(k.down)],[0,dial(k.up)]]},
  strip:{keep:'#saw',css:'#sentry h2,#sentry p{display:none}#saw{margin:0;gap:26px}body>section:has(#saw) .in{justify-content:flex-start;padding-top:26px}',secs:0,do:[]},
  chart_dark:{keep:'#plot',css:'h2,details,#tip,#landed>p,.two>div:last-child{display:none!important}.two{grid-template-columns:1fr;margin:0}#plot{height:560px}#amber{display:none}body,section:has(#plot){background:#0b0c10!important}section:has(#plot) .in{justify-content:flex-start!important;padding-top:14px;min-height:0!important}',secs:0,
    do:[[0,"document.documentElement.dataset.theme='dark';document.querySelector('#guess button').click()"],
      [0,"new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>{[...document.querySelectorAll('#plot text')].filter(t=>t.textContent==='Ask first').forEach(t=>t.remove());r()})))"]]},
  chart:{keep:'#plot',css:'.guess,details,#tip{display:none!important}#landed>p{display:none}',secs:0,do:[[0,"document.querySelector('#guess button').click()"]]},
});
const tick=`(ms)=>{for(const a of document.getAnimations()){a.pause();const end=a.effect.getComputedTiming().endTime,t=(a.currentTime||0)+ms;t>=end?a.finish():a.currentTime=t}}`;

(async()=>{
  const browser=await require(core).launch({executablePath:chrome,headless:true,args:['--hide-scrollbars']});
  const page=await browser.newPage();await page.setViewport({width:1280,height:720,deviceScaleFactor:1.5});
  await page.goto(url,{waitUntil:'networkidle0',timeout:120000});
  const {knob,live}=await page.evaluate(()=>fetch('data.json').then(r=>r.json()).then(d=>({knob:d.knob,live:d.live||[]})));
  // the moments at which the agent offered the person a fresh prompt: where the session can be cut
  const cuts=live.filter(e=>/you>/.test(e[1])).map(e=>e[0]);
  const all=shots({cut:n=>n?(cuts[n]||0):0,zero:knob.indexOf(0),down:knob.indexOf(-8),up:knob.indexOf(4)});
  for(const name of want.length?want:Object.keys(all)){
    const s=all[name],[width,height]=s.size||[1280,720];await page.setViewport({width,height,deviceScaleFactor:s.size?2:1.5});await page.goto(url,{waitUntil:'networkidle0',timeout:120000});await page.addStyleTag({content:css+only(s.keep)+s.css});await page.evaluate(()=>document.fonts.ready);
    const todo=[...s.do];
    if(!s.secs){for(const[,js]of todo)await page.evaluate(js);await page.evaluate(`(${tick})(5000)`);await page.screenshot({path:path.join(out,name+'.png')});console.log(name,'still');continue}
    const file=path.join(out,name+'.mp4'),ff=spawn('ffmpeg',['-y','-loglevel','error','-f','image2pipe','-c:v','mjpeg','-r',FPS,'-i','-','-c:v','libx264','-threads','2','-crf','16','-pix_fmt','yuv420p','-r',FPS,'-g',FPS,file],{stdio:['pipe','inherit','inherit']});
    const done=new Promise(r=>ff.on('close',r));
    for(let f=0;f<s.secs*FPS;f++){
      while(todo.length&&todo[0][0]<=f/FPS+1e-9)await page.evaluate(todo.shift()[1]);
      if(s.each)await page.evaluate(s.each(f));await page.evaluate(`(${tick})(${1000/FPS})`);
      const shot=Buffer.from(await page.screenshot({type:'jpeg',quality:95}));
      if(!ff.stdin.write(shot))await new Promise(r=>ff.stdin.once('drain',r))}
    ff.stdin.end();if(await done)throw Error('ffmpeg failed on '+name);console.log(name,s.secs+'s',fs.statSync(file).size)}
  await browser.close();
})().catch(e=>{console.error(e);process.exit(1)});
