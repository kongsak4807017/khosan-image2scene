"""Offline 3D z-buffer clay review. Not the native WebGL renderer or an anime shader.
Uses the identical mesh buffers exported by the repository ProcMeshBuilder.
"""
from pathlib import Path
import json,math,hashlib,subprocess,argparse,time
import numpy as np
from numba import njit
from PIL import Image
ROOT=Path(__file__).resolve().parent

@njit(cache=True)
def raster(xyz,colors,ids,tri,W,H):
 im=np.full((H,W,3),231,np.uint8);zbuf=np.full((H,W),np.inf,np.float32);obj=np.zeros((H,W),np.int32)
 for k in range(len(tri)):
  a,b,c=tri[k];x0,y0,z0=xyz[a];x1,y1,z1=xyz[b];x2,y2,z2=xyz[c]
  if min(z0,z1,z2)<.08:continue # Only geometry wholly in front; crossing ground faces are not certified.
  den=(y1-y2)*(x0-x2)+(x2-x1)*(y0-y2)
  if abs(den)<1e-8:continue
  xa=max(0,int(math.floor(min(x0,x1,x2))));xb=min(W-1,int(math.ceil(max(x0,x1,x2))))
  ya=max(0,int(math.floor(min(y0,y1,y2))));yb=min(H-1,int(math.ceil(max(y0,y1,y2))))
  for y in range(ya,yb+1):
   for x in range(xa,xb+1):
    aa=((y1-y2)*(x+.5-x2)+(x2-x1)*(y+.5-y2))/den
    bb=((y2-y0)*(x+.5-x2)+(x0-x2)*(y+.5-y2))/den;cc=1-aa-bb
    if aa<-.00001 or bb<-.00001 or cc<-.00001:continue
    inv=aa/z0+bb/z1+cc/z2
    if inv<=0:continue
    depth=1/inv
    if depth>=zbuf[y,x]:continue
    zbuf[y,x]=depth;obj[y,x]=ids[k]
    val=(colors[a]*aa/z0+colors[b]*bb/z1+colors[c]*cc/z2)/inv
    v=min(255,max(0,int(val+.5)));im[y,x,0]=v;im[y,x,1]=v;im[y,x,2]=v
 return im,obj

def camera(n):
 if not isinstance(n,int) or n<0 or n>=240:raise ValueError('frame must be 0..239')
 t=n/24;u=np.clip((t-2)/6.5,0,1);e=float(u*u*(3-2*u))
 return {'frame':n,'time_s':t,'eye':[.36*e,1.4+.035*e,10-.16*e],'yaw':-.022*e,'pitch':math.radians(15),'fov':44.0}

def render(vertices,tri,ids,n=0,W=1280,H=720,diagnostic_x=0):
 cam=camera(n);eye=np.array(cam['eye']);eye[0]+=diagnostic_x
 yaw=cam['yaw'];pitch=cam['pitch'];cp,sp,cy,sy=math.cos(pitch),math.sin(pitch),math.cos(yaw),math.sin(yaw)
 right=np.array([cy,0,sy]);up=np.array([-sy*sp,cp,cy*sp]);forward=np.array([cp*sy,sp,-cp*cy])
 rel=vertices[:,:3]-eye;depth=rel@forward;th=math.tan(math.radians(cam['fov'])/2)
 projected=np.column_stack((W/2+(rel@right)*H/(2*th*depth),H/2-(rel@up)*H/(2*th*depth),depth)).astype(np.float32)
 normals=vertices[:,3:6].astype(float);normals/=np.maximum(np.linalg.norm(normals,axis=1,keepdims=True),1e-9)
 view=-rel/np.maximum(np.linalg.norm(rel,axis=1,keepdims=True),1e-9);normals[np.sum(normals*view,axis=1)<0]*=-1
 light=np.array([-.4,.7,.5]);light/=np.linalg.norm(light)
 lambert=np.clip(normals@light,0,1)
 albedo=np.select([vertices[:,9]==21,vertices[:,9]==22],[.055,.25],default=.61)
 linear=albedo*(.55+.50*lambert)
 gray=np.where(linear<=.0031308,linear*12.92,1.055*np.maximum(linear,0)**(1/2.4)-.055)*255
 img,mask=raster(projected,gray.astype(np.float32),ids,tri,W,H)
 return img,mask,cam

def main():
 p=argparse.ArgumentParser();p.add_argument('--movie',action='store_true');a=p.parse_args()
 vertices=np.fromfile(ROOT/'output'/'vertices.bin',np.float32).reshape(-1,14);tri=np.fromfile(ROOT/'output'/'indices.bin',np.uint32).reshape(-1,3)
 groups=json.loads((ROOT/'output'/'groups.json').read_text());ids=np.zeros(len(tri),np.int32)
 for g in groups:ids[g['start']//3:(g['start']+g['count'])//3]=g['id']
 before={k:hashlib.sha256((ROOT/'output'/k).read_bytes()).hexdigest() for k in ['vertices.bin','indices.bin']}
 first,mask,_=render(vertices,tri,ids,0);Image.fromarray(first).save(ROOT/'qa'/'clay_000.png')
 for n in [119,239]:
  im,_,_=render(vertices,tri,ids,n);Image.fromarray(im).save(ROOT/'qa'/f'clay_{n:03d}.png')
 for name,dx in [('left',-.5),('right',.5)]:
  im,_,_=render(vertices,tri,ids,0,diagnostic_x=dx);Image.fromarray(im).save(ROOT/'qa'/f'clay_{name}.png')
 repeat,_,_=render(vertices,tri,ids,0)
 imagehash=lambda a:hashlib.sha256(a.tobytes()).hexdigest()
 report={'target':'CPU_NUMBA_ZBUFFER_CLAY','native_webgl_verified':False,'reason':'CPU geometry review selected. Native WebGL and Oriverse are not exercised by this script.',
   'source_anchor_s':120,'source_camera_solved':False,'motion':'AUTHORED_PARALLAX_TEST','vertices':len(vertices),'triangles':len(tri),'resolution':[1280,720],
   'repeat_frame_identical':imagehash(first)==imagehash(repeat),'geometry_before':before,'all_vertex_values_finite':bool(np.isfinite(vertices).all()),
   'group_visible_pixels':{g['name']:int(np.sum(mask==g['id'])) for g in groups},'limitations':['No native GPU proof','No shadows/ink/paint/film effects','Camera and hidden geometry inferred, not physically recovered','Anonymous silhouette only; no animation or interaction validation','Near-plane-crossing triangles skipped by CPU diagnostic rasterizer']}
 np.save(ROOT/'qa'/'object_ids.npy',mask)
 if a.movie:
  out=ROOT/'output'/'reference_first_clay_10s.mp4';clock=time.monotonic()
  proc=subprocess.Popen(['ffmpeg','-y','-loglevel','error','-f','rawvideo','-pixel_format','rgb24','-video_size','1280x720','-framerate','24','-i','-','-an','-c:v','libx264','-crf','18','-preset','fast','-pix_fmt','yuv420p','-movflags','+faststart',str(out)],stdin=subprocess.PIPE)
  trace=[]
  for n in range(240):
   im,_,cam=render(vertices,tri,ids,n);trace.append(cam);proc.stdin.write(im.tobytes())
   if n%60==0:print('rendered',n,flush=True)
  proc.stdin.close();assert proc.wait()==0
  report['render_wall_s']=time.monotonic()-clock
  report['video_probe']=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-show_format','-of','json',str(out)]))
  report['video_sha256']=hashlib.sha256(out.read_bytes()).hexdigest();(ROOT/'qa'/'camera_trace.json').write_text(json.dumps(trace,indent=2))
 report['geometry_after']={k:hashlib.sha256((ROOT/'output'/k).read_bytes()).hexdigest() for k in before}
 report['geometry_unchanged']=report['geometry_before']==report['geometry_after']
 (ROOT/'qa'/'cpu_verification.json').write_text(json.dumps(report,indent=2));print(json.dumps({k:v for k,v in report.items() if k!='video_probe'},indent=2))
if __name__=='__main__':main()
