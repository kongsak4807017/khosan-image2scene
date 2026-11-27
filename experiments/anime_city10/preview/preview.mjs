import {FPS,FRAME_COUNT,assertFrame,frameForElapsed,shotForFrame} from './clock.mjs';
const $=id=>document.getElementById(id), scene=$('scene'), stage=$('stage');
let engine=null, frame=0, playing=false, request=0, began=0, startFrame=0;
const enabled=()=>document.querySelectorAll('button[data-frame],#play,#restart,#timeline,#look');
function fit(){const w=Number($('quality').value),h=w*16/9;scene.style.width=w+'px';scene.style.height=h+'px';const scale=Math.min(stage.clientWidth/w,stage.clientHeight/h);scene.style.transform=`translate(-50%,-50%) scale(${scale})`;}
function update(){
  $('timeline').value=String(frame);$('time').textContent=`${(frame/FPS).toFixed(2)} / 10.00s`;
  $('play').textContent=playing?'หยุดชั่วคราว':frame===FRAME_COUNT-1?'เล่นอีกครั้ง':'เล่น 10 วินาที';
  document.querySelectorAll('[data-frame]').forEach((b,i)=>b.classList.toggle('active',i===shotForFrame(frame)));
}
function pause(){playing=false;cancelAnimationFrame(request);update();}
function fail(error){pause();enabled().forEach(e=>e.disabled=true);$('loading').hidden=false;$('loading').textContent='เปิด Preview ไม่สำเร็จ: '+String(error.message||error);$('status').textContent='ลองเปิดใน Chrome / Safari ที่รองรับ WebGL2';window.__CITY10_PREVIEW_ERROR__=String(error.message||error);}
function draw(n){assertFrame(n);if(!engine)throw new Error('Engine not ready');const state=engine.seekFrame(n);frame=n;update();return state;}
function tick(now){if(!playing)return;try{const next=frameForElapsed(startFrame,Math.max(0,now-began));if(next!==frame)draw(next);if((now-began)>=((FRAME_COUNT-startFrame)/FPS)*1000){pause();return;}request=requestAnimationFrame(tick);}catch(e){fail(e);}}
$('play').addEventListener('click',()=>{try{if(playing){pause();return;}if(frame===FRAME_COUNT-1)draw(0);startFrame=frame;began=performance.now();playing=true;update();request=requestAnimationFrame(tick);}catch(e){fail(e);}});
$('restart').addEventListener('click',()=>{try{pause();draw(0);}catch(e){fail(e);}});
$('timeline').addEventListener('input',()=>{try{pause();draw(Number($('timeline').value));}catch(e){fail(e);}});
document.querySelectorAll('[data-frame]').forEach(b=>b.addEventListener('click',()=>{try{pause();draw(Number(b.dataset.frame));}catch(e){fail(e);}}));
$('look').addEventListener('change',()=>{try{pause();engine.setAnime($('look').value==='cel');draw(frame);}catch(e){fail(e);}});
$('quality').addEventListener('change',()=>{pause();fit();if(engine)requestAnimationFrame(()=>{try{draw(frame);}catch(e){fail(e);}});});
$('fullscreen').addEventListener('click',async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await stage.requestFullscreen();}catch{$('status').textContent='เบราว์เซอร์นี้ไม่รองรับเต็มหน้าจอ ใช้แนวนอนหรือซูมหน้าแทนได้';}});
window.addEventListener('resize',fit);document.addEventListener('fullscreenchange',fit);document.addEventListener('visibilitychange',()=>{if(document.hidden)pause();});
const observer=new ResizeObserver(fit);observer.observe(stage);fit();
window.addEventListener('pagehide',()=>{pause();observer.disconnect();},{once:true});
async function initialise(){
  const deadline=performance.now()+120000;
  while(performance.now()<deadline){
    const win=scene.contentWindow;
    if(win?.__CITY10_ERROR__)throw new Error(win.__CITY10_ERROR__);
    if(win?.__SCENE_READY__ && win.KHOSAN_CITY10){engine=win.KHOSAN_CITY10;break;}
    await new Promise(resolve=>setTimeout(resolve,100));
  }
  if(!engine)throw new Error('Image2Scene initialisation timed out');
  draw(0);const meta=await engine.metadata();
  $('status').textContent=`Image2Scene · ${meta.triangles.toLocaleString()} triangles · 24fps timeline · ไม่มีเสียง`;
  $('loading').hidden=true;enabled().forEach(e=>e.disabled=false);
  window.__CITY10_PREVIEW__={seekFrame(n){pause();return draw(n);},pause,getState:()=>({frame,playing}),metadata:()=>engine.metadata()};
  window.__CITY10_PREVIEW_READY__=true;
}
initialise().catch(fail);
