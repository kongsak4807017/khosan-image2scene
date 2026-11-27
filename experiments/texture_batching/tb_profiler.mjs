/** Native WebGL2 draw/pass collector. Opt-in; no gl.finish, readPixels or busy wait. */
export function createProfiler(gl, {now=()=>performance.now(), maxFrames=1200, maxPendingQueries=32}={}) {
  for(const [key,value] of Object.entries({maxFrames,maxPendingQueries})) {
    if(!Number.isSafeInteger(value)||value<1||value>100000) throw new RangeError(`Invalid ${key}`);
  }
  const ext=gl.getExtension('EXT_disjoint_timer_query_webgl2');
  const native={}, wrappers={}, samples=[], pending=[];
  let enabled=false, disposed=false, active=null, previous=null;
  let status=ext?'AVAILABLE':'UNAVAILABLE';
  const clearQueries=(disjoint=false)=>{
    for(const item of pending.splice(0)) {
      item.record.gpu_ms=null;
      if(disjoint) item.record.gpu_disjoint=true;
      gl.deleteQuery(item.query);
    }
  };
  function poll() {
    if(!ext||disposed)return;
    if(gl.isContextLost?.()||gl.getParameter(ext.GPU_DISJOINT_EXT)) {
      clearQueries(true);if(active)active.record.gpu_disjoint=true;return;
    }
    for(let i=pending.length-1;i>=0;i--) {
      const item=pending[i];
      if(gl.getQueryParameter(item.query,gl.QUERY_RESULT_AVAILABLE)) {
        const ns=gl.getQueryParameter(item.query,gl.QUERY_RESULT);
        if(Number.isFinite(ns)&&ns>=0) item.record.gpu_ms=ns/1e6;
        gl.deleteQuery(item.query);pending.splice(i,1);
      }
    }
  }
  function count(mode,count,instances=1) {
    if(!active)return;
    const r=active.record, pass=active.pass;
    r.draw_calls++;r.pass_calls[pass]=(r.pass_calls[pass]??0)+1;
    let triangles=0;
    if(mode===gl.TRIANGLES)triangles=Math.floor(count/3);
    else if(mode===gl.TRIANGLE_STRIP||mode===gl.TRIANGLE_FAN)triangles=Math.max(0,count-2);
    r.triangles+=triangles*instances;
  }
  for(const name of ['drawArrays','drawElements','drawArraysInstanced','drawElementsInstanced']) {
    if(typeof gl[name]!=='function')throw new TypeError(`WebGL2 ${name} missing`);
    native[name]=gl[name];
    wrappers[name]=function(...a) {
      const result=native[name].apply(gl,a);
      count(a[0],name.startsWith('drawArrays')?a[2]:a[1],name.endsWith('Instanced')?a[name.startsWith('drawArrays')?3:4]:1);
      return result;
    };
    gl[name]=wrappers[name];
  }
  function endFrame() {
    if(!active)return;
    const item=active;active=null;
    item.record.cpu_submit_ms=Math.max(0,now()-item.start);
    if(item.query) {
      gl.endQuery(ext.TIME_ELAPSED_EXT);
      // A disjoint event can be observed while this frame is still active.
      // Such a query stays invalid even if the disjoint flag later resets.
      if(item.record.gpu_disjoint) gl.deleteQuery(item.query);
      else pending.push({query:item.query,record:item.record});
    }
    if(item.record.frame_interval_ms>0) samples.push(item.record);
  }
  return {
    get records(){return samples.map(f=>({...f,pass_calls:{...f.pass_calls}}));},
    get gpuStatus(){return status;},
    get pendingCount(){return pending.length;},
    start(){
      if(disposed||enabled||active)throw new Error('collector already active or disposed');
      clearQueries();samples.length=0;previous=null;enabled=true;
    },
    beginFrame(timestamp){
      if(!enabled)return false;
      if(active)throw new Error('frame already active');
      if(typeof timestamp!=='number'||!Number.isFinite(timestamp)||(previous!==null&&timestamp<=previous))throw new RangeError('Invalid frame timestamp');
      if(samples.length>=maxFrames){enabled=false;return false;}
      poll();
      const r={frame_interval_ms:previous===null?0:timestamp-previous,cpu_submit_ms:0,draw_calls:0,triangles:0,pass_calls:{},gpu_ms:null,gpu_disjoint:false};
      previous=timestamp;
      active={record:r,start:now(),pass:'unclassified',query:null};
      if(ext&&!gl.isContextLost?.()&&!gl.getParameter(ext.GPU_DISJOINT_EXT)&&pending.length<maxPendingQueries && !gl.getQuery(ext.TIME_ELAPSED_EXT,gl.CURRENT_QUERY)) {
        const query=gl.createQuery();
        if(query){gl.beginQuery(ext.TIME_ELAPSED_EXT,query);active.query=query;}
      }
      return true;
    },
    setPass(name){
      if(typeof name!=='string'||!name||name.length>100)throw new TypeError('Invalid pass name');
      if(active)active.pass=name;
    },
    endFrame,
    stop(){endFrame();enabled=false;},
    poll,
    expirePending(){clearQueries();},
    dispose(){
      if(disposed)return;
      endFrame();enabled=false;clearQueries();disposed=true;
      for(const name of Object.keys(native))if(gl[name]===wrappers[name])gl[name]=native[name];
    }
  };
}
