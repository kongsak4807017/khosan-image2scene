// Inserted into FS_SOLID after its existing semantic-ID branch.
// Static facade only: v_op is geometry-local and world variation is world-locked.
  vec3 anN=normalize(v_wn)*(gl_FrontFacing?1.0:-1.0);
  vec3 anL=normalize(u_sun.xyz),anV=normalize(u_cam.xyz-v_wp);
  float anDot=dot(anN,anL);
  float anAA=max(fwidth(anDot)*1.2,0.018);
  float anShadow=sampleShadow(v_wp,anN,anL);
  float anBand=smoothstep(0.18-anAA,0.18+anAA,anDot)*smoothstep(0.42,0.58,anShadow);
  vec3 anBase=u_palette[clamp(v_mat,0,23)];
  vec3 anP=v_op;
  float anBroad=vnoise2(v_wp.xz*0.72+v_wp.y*0.11);
  float anGrain=vnoise2(vec2(anP.x*0.8+anP.z*0.4,anP.y*18.0));
  float anFoot=max(length(fwidth(anP)),0.0001);
  float anFine=1.0-smoothstep(0.015,0.07,anFoot);
  bool anPaint=!(v_mat==3||v_mat==4||v_mat==10||v_mat==21);
  if(anPaint){
    anBase*=0.94+0.12*anBroad;
    if(v_mat==1||v_mat==5)anBase*=1.0+(anGrain-0.5)*0.14*anFine;
    else anBase*=1.0+(texture(tD,v_wp.xz*0.22+v_wp.y*0.07).a-0.5)*0.09*anFine;
  }
  vec2 anVis=vol(v_wp);
  vec3 anCool=vec3(0.62,0.71,0.88),anWarm=vec3(1.65,1.52,1.28);
  vec3 anColor=anBase*mix(anCool,anWarm,anBand);
  anColor*=mix(0.72,1.0,clamp(v_ao,0.0,1.0))*mix(0.82,1.0,anVis.x);
  if(v_mat==3||v_mat==4){
    float fr=pow(1.0-max(dot(anN,anV),0.0),3.0);
    anColor=mix(anColor,fogColor(reflect(-anV,anN))*0.55,0.20+fr*0.35);
  }
  fragColor=vec4(applyFog(anColor,v_wp,0.65),1.0);
  return;
