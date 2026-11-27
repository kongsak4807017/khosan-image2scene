uniform sampler2D anNormals,anObjects,anParts;
uniform int anDebug;
float anInkAt(ivec2 p){
  ivec2 mx=textureSize(anNormals,0)-1;
  vec4 n0=texelFetch(anNormals,p,0),id0=texelFetch(anObjects,p,0);
  if(n0.a<0.5)return 0.0;
  vec3 N=normalize(n0.xyz*2.0-1.0);
  float d0=linDepth(texelFetch(tDp,p,0).r),edge=0.0;
  for(int k=0;k<8;k++){
    float angle=float(k)*0.785398163;
    ivec2 q=clamp(p+ivec2(round(vec2(cos(angle),sin(angle))*1.0)),ivec2(0),mx);
    vec4 nn=texelFetch(anNormals,q,0),ii=texelFetch(anObjects,q,0);
    float d1=linDepth(texelFetch(tDp,q,0).r);
    float delta=abs(d1-d0)/max(min(d1,d0),0.08);
    float silhouette=nn.a<0.5?1.0:0.0;
    float depthEdge=smoothstep(0.012,0.045,delta);
    float normEdge=nn.a>0.5?1.0-smoothstep(0.62,0.82,dot(N,normalize(nn.xyz*2.0-1.0))):0.0;
    float idEdge=length(ii.rgb-id0.rgb)>0.002?0.6:0.0;
    // Do not put equal-strength lines on every surface or coplanar part seam.
    edge=max(edge,max(silhouette,max(depthEdge,max(normEdge*0.42,idEdge*depthEdge))));
  }
  return edge*mix(0.8,0.5,smoothstep(12.0,40.0,d0));
}
