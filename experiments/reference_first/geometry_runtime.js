// Geometry derived from manually inspected 120.00s source frame. No reference raster in this file.
let weaveDraws=[],weaveVertices,weaveIndices;
function rfPoint(u,v,depth){
  const p=RF_SPEC.camera.pitch_deg*Math.PI/180,th=Math.tan(RF_SPEC.camera.fov_deg*Math.PI/360);
  const xx=(2*u-1)*th*RF_SPEC.camera.aspect*depth, yy=(1-2*v)*th*depth,e=RF_SPEC.camera.eye;
  return [e[0]+xx,e[1]+yy*Math.cos(p)+depth*Math.sin(p),e[2]+yy*Math.sin(p)-depth*Math.cos(p)];
}
function rebuildWeaveGeometry(){
  const b=new ProcMeshBuilder();weaveDraws=[];
  const group=(name,fn)=>{const start=b.i.length;fn();weaveDraws.push({name,id:weaveDraws.length+1,start,count:b.i.length-start});};
  // Extruded profiles are closed volumes in world space, not camera-facing cards.
  const prism=(uv,d,thick,mat=22)=>{
    const front=uv.map(p=>rfPoint(p[0],p[1],d)),back=uv.map(p=>rfPoint(p[0],p[1],d+thick));
    for(let i=1;i<uv.length-1;i++){b.addTri(front[0],front[i+1],front[i],mat);b.addTri(back[0],back[i],back[i+1],mat);}
    for(let i=0;i<uv.length;i++){const j=(i+1)%uv.length;b.addQuad(front[i],front[j],back[j],back[i],mat);}
  };
  const rect=(x0,y0,x1,y1,d,t,mat)=>prism([[x0,y0],[x1,y0],[x1,y1],[x0,y1]],d,t,mat);
  const line=(uv,d,r,mat=22)=>b.tube(uv.map(p=>rfPoint(p[0],p[1],d)),r,12,true,mat);
  const ell=(u,v,d,sx,sy,sz,mat=22)=>{const p=rfPoint(u,v,d);b.organicCanopy(...p,sx,sy,sz,mat,Math.floor(u*139+v*17));};
  const tire=(u,v,d,r,depth,mat=22)=>{
    const a=rfPoint(u,v,d),end=[a[0]+depth*.46,a[1],a[2]-depth*.89];
    b.tube([a,end],r,32,true,mat);
    // Rounded front and two nested hubs have actual depth.
    const pts=Array.from({length:49},(_,i)=>{const q=i/48*Math.PI*2;return [a[0]+Math.cos(q)*r,a[1]+Math.sin(q)*r,a[2]+.022];});
    b.tube(pts,r*.12,10,false,23);
    b.tube([[a[0],a[1],a[2]+.01],[a[0],a[1],a[2]+.07]],r*.72,32,true,21);
    b.tube([[a[0],a[1],a[2]+.07],[a[0],a[1],a[2]+.11]],r*.24,20,true,22);
  };
  group('distant_skyline',()=>{
    const towers=[[.345,.36,.405,.88,50],[.417,.165,.54,.88,65],[.545,.43,.605,.91,54],[.626,.08,.716,.85,65],[.6,.59,.67,.94,40],[.70,.35,.8,.88,60]];
    for(const [x0,y0,x1,y1,d] of towers){
      const cut=(x1-x0)*.15;prism([[x0+cut,y0],[x1-cut,y0],[x1,y0+.035],[x1,y1],[x0,y1],[x0,y0+.035]],d,5,23);
      for(let j=1;j<5;j++)line([[x0+(x1-x0)*j/5,y0+.05],[x0+(x1-x0)*j/5,y1]],d-.12,.035,22);
    }
  });
  group('tree_mass_midground',()=>{
    for(let i=0;i<27;i++){const u=.28+i*.019,v=.86+.035*Math.sin(i*1.7),d=24+(i%4)*1.2;ell(u,v,d,1.0+(i%3)*.18,1.4+(i%4)*.14,1.1,22);}
  });
  group('ground_below_frame',()=>{b.bevelBox(0,-.25,-15,90,.4,110,.04,22);});
  group('left_heavy_chassis',()=>{
    prism([[-.2,-.18],[.348,-.18],[.344,.97],[.29,1.2],[-.2,1.2]],5.8,2.4,21);
    rect(-.12,-.1,.093,1.15,5.5,.4,22);
    for(let j=0;j<12;j++)line([[-.08,j*.1],[.086,j*.1]],5.46,.012,23);
    line([[.091,-.1],[.091,1.1]],5.43,.055,23);
  });
  group('left_six_cylinders',()=>{
    const rows=[[.149,.035],[.153,.19],[.165,.357],[.177,.534],[.196,.716],[.219,.925]];
    rows.forEach(([u,v],i)=>{tire(u,v,5.2,.29+i*.006,1.05);line([[u+.035,v+.035],[u+.07,v+.065],[u+.095,v+.035]],5.35,.04,23);});
  });
  group('suspended_equipment_box',()=>{
    prism([[.35,.026],[.59,.025],[.608,.053],[.608,.299],[.586,.323],[.346,.323]],7,.5,22);
    rect(.364,.062,.594,.274,6.95,.03,23);
    for(const u of [.35,.605]){line([[u,.05],[u,.296]],6.9,.055,23);}
    line([[.35,.034],[.592,.034],[.608,.058]],6.85,.06,23);
    for(const u of [.454,.558]){line([[u,-.08],[u,.08]],6.7,.035,21);}
    // Non-readable recesses stand in for source sign graphics; not replacement writing.
    for(let i=0;i<5;i++)rect(.375+i*.04,.09,.392+i*.04,.19,6.83,.02,21);
    for(let i=0;i<5;i++)line([[.42+i*.034,.26],[.435+i*.034,.226],[.447+i*.034,.316]],6.78,.048,22);
  });
  group('right_truck_cab',()=>{
    prism([[.713,.272],[.746,.178],[.831,.175],[.853,.22],[.831,.748],[.714,.767]],7.8,2.8,23);
    prism([[.734,.276],[.762,.215],[.79,.216],[.778,.41],[.73,.415]],7.73,.025,21);
    prism([[.793,.211],[.83,.212],[.827,.381],[.787,.401]],7.72,.02,22);
    line([[.72,.44],[.805,.445],[.79,.72],[.72,.74],[.72,.44]],7.69,.022,21);
    rect(.741,.536,.755,.562,7.64,.03,21);
    for(let i=0;i<7;i++)line([[.786,.282+i*.036],[.806,.254+i*.036]],7.61,.024,21);
    line([[.724,.31],[.698,.31],[.677,.345]],7.57,.04,22);
    rect(.661,.348,.694,.445,7.6,.14,22);rect(.666,.354,.689,.434,7.56,.01,23);
    rect(.658,.458,.69,.492,7.6,.11,22);rect(.662,.463,.685,.484,7.55,.01,23);
    line([[.698,.46],[.716,.48]],7.61,.035,22);
    prism([[.713,.764],[.827,.738],[.839,.793],[.718,.836]],7.6,.6,21);
    tire(.744,.898,8.0,.77,.6,21);
    for(let i=0;i<3;i++)rect(.721,.723+i*.026,.785,.731+i*.026,7.4,.06,22);
  });
  group('right_cargo_and_cover',()=>{
    prism([[.871,-.09],[1.13,-.09],[1.13,.49],[.821,.549]],6.75,4.0,22);
    for(let i=0;i<14;i++){
      const u=.858+i*.021;line([[u+.055,-.035],[u+.026,.17],[u,.505]],6.65,.018,21);
    }
    prism([[.828,.55],[1.13,.472],[1.13,.731],[.81,.789]],6.6,2.8,21);
    for(let i=0;i<12;i++)line([[.84+i*.022,.55-i*.005],[.824+i*.022,.775-i*.005]],6.5,.038,22);
    prism([[.818,.799],[1.11,.735],[1.11,1.17],[.806,1.17]],6.62,2.2,23);
    for(let i=0;i<4;i++)line([[.839+i*.055,.838],[.875+i*.055,.819]],6.53,.025,21);
    tire(.962,1.015,6.44,.7,.5,21);
  });
  group('cropped_car_left',()=>{
    prism([[-.11,.726],[.002,.728],[.052,.778],[.084,.879],[.116,.912],[.13,.969],[.125,1.10],[-.1,1.1]],4.3,1.7,22);
    prism([[.003,.749],[.044,.791],[.068,.87],[.014,.835]],4.21,.035,21);
    line([[.003,.742],[.048,.787],[.079,.882]],4.16,.024,23);
    line([[.017,.844],[.019,1.04]],4.14,.013,21);
    rect(.024,.895,.042,.903,4.1,.018,21);rect(.086,.847,.105,.864,4.06,.07,23);
    tire(.093,1.04,4.2,.22,.4,21);
  });
  group('central_scale_mannequin',()=>{
    // Anonymous stand-in for screen-space human scale/pose only, not a character asset.
    ell(.481,.771,6.5,.105,.151,.11,22);
    ell(.476,.799,6.49,.125,.29,.10,21);
    prism([[.476,.81],[.495,.817],[.493,.895],[.497,.957],[.46,.957],[.462,.89],[.465,.84]],6.45,.20,21);
    line([[.493,.817],[.516,.862],[.496,.888]],6.38,.027,23);
    line([[.466,.827],[.455,.866],[.46,.91]],6.37,.026,23);
    line([[.468,.956],[.468,1.085]],6.42,.038,23);line([[.488,.956],[.489,1.085]],6.42,.038,23);
    rect(.441,.808,.467,.874,6.2,.17,22);
    line([[.462,.814],[.472,.793],[.48,.816]],6.2,.017,22);
  });
  weaveVertices=new Float32Array(b.v);weaveIndices=new Uint32Array(b.i);
  const empty=new ProcMeshBuilder();uploadSolidGeometry([null,b,empty,empty,empty,empty]);
  COLLIDERS=[];surfaceNetCount=27;gravelChunks=foliageBlades=leafInstanceCount=0;
  rebuildVolumetricSkylight(DIMS);updateManifestStats();
}
function drawWeaveIds(){
  const loc=gl.getUniformLocation(pSolid,'u_weave_pick');
  for(const r of weaveDraws){gl.uniform1i(loc,r.id);gl.drawElements(gl.TRIANGLES,r.count,gl.UNSIGNED_INT,r.start*4);}
  gl.uniform1i(loc,0);
}
function startWeaveOrbit(){} // legacy UI disabled by capture adapter
function advanceWeaveOrbit(){}
