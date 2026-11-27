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
  // Material structure remains visible: derivative-filtered lines, never screen-space noise.
  if (v_mat == 1) {
    float course=v_wp.y*5.2;
    float distLine=min(fract(course),1.0-fract(course));
    float aa=max(fwidth(course)*0.65,0.002);
    float line=(1.0-smoothstep(0.018-aa,0.018+aa,distLine))*min(1.0,0.035/aa);
    float plank=hash3(vec3(floor(course),2.0,5.0));
    anBase*=mix(0.90,1.10,plank)*(1.0-line*0.23);
  } else if (v_mat == 5) {
    float course=(abs(anN.y)>0.7?v_wp.x:v_wp.y)*5.8;
    float d=min(fract(course),1.0-fract(course));
    float aa=max(fwidth(course)*0.65,0.002);
    float line=(1.0-smoothstep(0.014-aa,0.014+aa,d))*min(1.0,0.03/aa);
    anBase*=1.0-line*0.18;
  } else if (v_mat == 6) {
    vec2 grid=vec2(v_wp.x*2.2+0.5*floor(v_wp.z*2.2),v_wp.z*2.2);
    vec2 d=min(fract(grid),1.0-fract(grid));
    vec2 aa=max(fwidth(grid)*0.65,vec2(0.002));
    vec2 lines=(1.0-smoothstep(vec2(0.035)-aa,vec2(0.035)+aa,d))*min(vec2(1.0),vec2(0.07)/aa);
    float tile=hash3(vec3(floor(grid),6.0));
    anBase*=mix(0.86,1.13,tile);
    anBase=mix(anBase,vec3(0.46,0.44,0.38),max(lines.x,lines.y)*0.72);
  } else if (v_mat == 0) {
    float mass=vnoise2(v_wp.xz*0.28)*0.7+vnoise2(v_wp.xz*1.8)*0.3;
    anBase*=mix(vec3(0.83,0.94,0.77),vec3(1.14,1.10,0.9),mass);
  } else if (v_mat == 4) {
    vec2 grid=v_uv*vec2(4.0,8.0);
    vec2 d=min(fract(grid),1.0-fract(grid));
    vec2 aa=max(fwidth(grid)*0.65,vec2(0.002));
    vec2 lines=(1.0-smoothstep(vec2(0.024)-aa,vec2(0.024)+aa,d))*min(vec2(1.0),vec2(0.05)/aa);
    anBase=mix(anBase,vec3(0.38,0.45,0.49),max(lines.x,lines.y)*0.66);
  } else if (v_mat == 21) {
    // Authored PanelGrid palette, instead of the engine's generic slot-21 actor override.
    anBase=vec3(0.26,0.32,0.35);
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
