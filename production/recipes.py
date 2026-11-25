"""Versioned architectural and prop recipes in Weave centimeters."""

from math import atan2, cos, degrees, hypot, pi, sin, sqrt
from random import Random

from movie2scene.weave_facade_geometry import array, box, sweep


def cage(points, faces):
    return {"type": "cage", "points": points, "faces": faces}


def lathe(profile, segments=36, closed_profile=False):
    if closed_profile:
        profile = [*profile, profile[0]]
    points = [(r*cos(2*pi*i/segments), r*sin(2*pi*i/segments), z)
              for r, z in profile for i in range(segments)]
    faces = [((j-1)*segments+i, (j-1)*segments+(i+1)%segments,
              j*segments+(i+1)%segments, j*segments+i)
             for j in range(1, len(profile)) for i in range(segments)]
    if not closed_profile:
        base, cap = len(points), len(points)+1
        points.extend(((0,0,profile[0][1]), (0,0,profile[-1][1])))
        top = base-segments
        for i in range(segments):
            j = (i+1)%segments
            faces.extend(((base,j,i),(cap,top+i,top+j)))
    return cage(points, faces)


def tube(points, radii, segments=9):
    vertices = []
    for j, (x, y, z) in enumerate(points):
        a, b = points[max(0, j-1)], points[min(len(points)-1, j+1)]
        dx, dy, dz = [v-u for u, v in zip(a, b)]
        length = sqrt(dx*dx+dy*dy+dz*dz)
        nx, ny, nz = dx/length, dy/length, dz/length
        xy = hypot(nx, ny)
        ux, uy = (-ny/xy, nx/xy) if xy > 0.00001 else (1.0, 0.0)
        vx, vy, vz = -nz*uy, nz*ux, nx*uy-ny*ux
        r = radii[j]
        for i in range(segments):
            c, s = cos(2*pi*i/segments)*r, sin(2*pi*i/segments)*r
            vertices.append((x+c*ux+s*vx, y+c*uy+s*vy, z+s*vz))
    faces = [(j*segments+i, j*segments+(i+1)%segments,
              (j+1)*segments+(i+1)%segments, (j+1)*segments+i)
             for j in range(len(points)-1) for i in range(segments)]
    faces.extend([tuple(reversed(range(segments))),
                  tuple(range(len(vertices)-segments, len(vertices)))])
    return cage(vertices, faces)


def terrain(add, p, rng):
    w, d = p["width"], p["depth"]
    add("Ground", "soil", box((0, 0, -20), (w, d, 40), 10))
    for j in range(4):
        # Profiled ridges sit beyond the cleared building platform.
        x, y, r = -w*(0.23+0.06*j), d*(j-1.5)*0.22, w*(0.10+0.04*j)
        peak = p["relief"]*(0.55+rng.random()*0.45)
        profile = [(r, 0), (0.92*r, peak*.17), (.73*r, peak*.57),
                   (.43*r, peak*.89), (.10*r, peak), (.02*r, peak+.5)]
        model = lathe(profile, 32)
        model["points"] = [(a+x, b*.77+y, c-1) for a,b,c in model["points"]]
        add(f"Ridge{j}", "ridge", model, False)
    return {"ground_top": (0, 0, 0)}


def deck(add, p, _rng):
    w, d, z = p["width"], p["depth"], p["height"]
    add("Foundation", "foot", box((0, 0, (z-4)/2), (w-7, d-7, z-4), 2))
    count = round(d/22)
    board_width = d/count
    for i in range(count):
        y = (i+.5)*board_width-d*.5
        add(f"DeckBoard{i:02}", "board" if i%5 else "trim",
            box((0, y, z-2), (w, board_width-.6, 4), .38))
    add("EntryStep", "foot", box((w/2+19, 0, z/4), (49, p["entry_width"], z/2), 2.8))
    return {"deck_top": (0, 0, z)}


def room(add, p, _rng):
    x, y = p["depth"]/2, p["width"]/2
    h0, h1 = p["front_height"], p["rear_height"]
    for end, height in ((-x, h1), (x, h0)):
        for side in (-1, 1):
            tag = ("Back" if end < 0 else "Front") + ("Left" if side > 0 else "Right")
            add(tag+"Foot", "foot", box((end, side*y, 11), (39, 37, 22), 3))
            add(tag+"Post", "beam", box((end, side*y, (height+17)/2), (24, 24, height-17), 2))
            add(tag+"Capital", "trim", box((end, side*y, height-8), (35, 35, 14), 1.6))
            add(tag+"Knee", "beam", sweep([(end,side*y,height-68),(end*.83,side*y,height-8)], 9, 10), False)
        add(("Back" if end < 0 else "Front")+"Beam", "beam",
            box((end,0,height-6),(21,p["width"]+28,24),2))
    for i in (-1, 1):
        y1=i*y
        add(f"SideRoofBeam{int(i>0)}", "beam", sweep([(-x,y1,h1-4),(x,y1,h0-4)], 17, 19))
        z = min(h0,h1)*.7
        add(f"SideReturn{int(i>0)}", "wall",
            box((-x*.53,y1,z/2),(x*.94,15,z),1.6))
        add(f"SideWindowSill{int(i>0)}", "trim",
            box((-x*.53,y1,z+3),(x*.94,25,9),1.2), False)
    left= p["doorway"]/2
    wall_width=y-left
    for i in (-1,1):
        mid=i*(left+wall_width/2)
        add(f"RearWall{int(i>0)}", "wall", box((-x,mid,(h1-8)/2),(19,wall_width,h1-8),2.4))
        add(f"DoorJamb{int(i>0)}", "trim", box((-x+5,i*left,101),(27,15,202),1.5))
        for k in range(4):
            ht=35+k*44
            add(f"Rail{int(i>0)}_{k}", "trim", box((-x+11,mid,ht),(8,wall_width-8,4),.55), False)
    add("DoorHead", "trim", box((-x+5,0,210),(28,p["doorway"]+22,20),2))
    add("RearTransom", "wall", box((-x,0,(h1+215)/2),(20,p["doorway"]+4,h1-215),1.4))
    for i in (-1,1):
        mid = i*(y-74)
        add(f"FrontGuard{int(i>0)}", "trim", box((x-7,mid,92),(12,148,13),1.5))
        for k in range(7):
            add(f"GuardSpindle{int(i>0)}_{k}", "beam", box((x-7,mid+(k-3)*20,44),(7,7,88),.9))
    return {"threshold": (-x, 0, 0), "entry": (x,0,0)}


def roof(add, p, _rng):
    run, w, rise = p["run"], p["width"], p["rise"]
    pitch = degrees(atan2(rise,run))
    add("RoofDeck", "wood", box((0,0,0),(hypot(run,rise),w,12),2,pitch=pitch))
    count=max(3,round(w/29))
    step=w/count
    strip=box((0,-w/2+step/2,8),(hypot(run,rise)+5,step-.8,4),.55,pitch=pitch)
    add("StandingSeams", "tile", array(strip,(count,(0,step,0))),False)
    line=box((0,-w/2+step,11),(hypot(run,rise)+5,2.3,4.3),.5,pitch=pitch)
    add("Joinery", "trim", array(line, (count-1,(0,step,0))),False)
    for xsign in (-1, 1):
        add(f"Fascia{int(xsign>0)}", "wood",
            box((xsign*run/2,0,-xsign*rise/2-7),(18,w+8,28),2.1),False)
    return {"eave": (run/2, 0, -rise/2-6)}


def walk(add, p, rng):
    length, width = p["length"], p["width"]
    count=max(3,round(length/42))
    pitch=length/count
    for i in range(count):
        bend=p["bend"]*sin((i+.3)/count*pi)
        for j in (-1,1):
            add(f"Flag{i:02}_{int(j>0)}", "stone" if (i+j)%4 else "edge",
                box(((i+.5)*pitch,bend+j*width*.25,2+rng.random()*1.8),
                    (pitch-1.8,width*.49-1.2,5),2))
    return {}


def table(add, p, _rng):
    width, depth, h = p["width"], p["depth"], p["height"]
    add("Top", "top", box((0,0,h-4),(width,depth,8),2.2))
    for y in (-depth*.28,depth*.28):
        sign=int(y>0)
        add(f"Foot{sign}", "wood", box((0,y,4),(width*.83,22,8),2))
        add(f"Leg{sign}", "wood", box((0,y,h/2),(18,18,h-11),3))
        add(f"Brace{sign}", "metal", sweep([(-width*.32,y,h-10),(0,y,34),(width*.32,y,h-10)],4,6),False)
        add(f"Joinery{sign}", "wood", box((0,y,h-14),(width*.89,21,15),2.6))
    add("Tie", "wood", box((0,0,h*.35),(14,depth*.66,12),1.8))
    return {"top":(0,0,h)}


def joinery_stool(add, p, _rng):
    w,d,h = (p[key] for key in ("width","depth","height"))
    seat, leg = p["seat_thickness"],p["leg_width"]
    if seat>=h*.20 or leg>=min(w,d)*.25:
        raise ValueError("Stool seat and legs must fit the frame proportions")
    add("Seat","paint",box((0,0,h-seat/2),(w,d,seat),.36))
    bottom_x,bottom_y = w*.385,d*.383
    top_x,top_y = w*.345,d*.338
    for sx in (-1,1):
        for sy in (-1,1):
            points = []
            for z,r in ((0,leg*.49),(h*.045,leg*.49),(h-seat-.9,leg*.415),(h-seat+.12,leg*.412)):
                u = z/(h-seat+.12)
                x = sx*(bottom_x+(top_x-bottom_x)*u)
                y = sy*(bottom_y+(top_y-bottom_y)*u)
                b = r-.21
                ring = ((r,b),(b,r),(-b,r),(-r,b),(-r,-b),(-b,-r),(b,-r),(r,-b))
                points.extend((x+a,y+c,z) for a,c in ring)
            sides = [(8*j+i,8*j+(i+1)%8,8*(j+1)+(i+1)%8,8*(j+1)+i)
                     for j in range(3) for i in range(8)]
            solid = cage(points,[tuple(reversed(range(8))),*sides,tuple(range(24,32))])
            add(f"Leg{int(sx>0)}{int(sy>0)}","wood",solid)
    for level,span_ratio,thickness in ((h*.265,.375,h*.066),(h-seat-h*.055,.347,h*.11)):
        key = "Stretcher" if level<h*.5 else "Apron"
        for side in (-1,1):
            i = int(side>0)
            add(f"{key}X{i}","wood",box((0,side*d*span_ratio,level),(w*.716,leg*.60,thickness),.21))
            add(f"{key}Y{i}","wood",box((side*w*span_ratio,0,level),(leg*.60,d*.716,thickness),.21))
    return {"seat":(0,0,h)}


def bowl(add, p, _rng):
    r,h=p["radius"],p["height"]
    add("Ceramic", "ceramic", lathe([(r*.38,0),(r*.41,.04*h),(r*.43,.16*h),(r*.69,.4*h),
        (r*.88,.64*h),(r*.98,.85*h),(r,h*.98),(r*.96,h),(r*.9,h*.95),(r*.86,h*.78),
        (r*.75,h*.56),(r*.57,h*.33),(r*.32,h*.20),(.3,h*.16)],64))
    add("Rim", "rim", lathe([(r*.95,h*.94),(r*1.002,h*.96),(r*1.007,h*.985),(r*.99,h),
                            (r*.96,h*1.006),(r*.94,h*.993),(r*.94,h*.95)],64,closed_profile=True),False)
    return {"base":(0,0,0),"grip":(0,-r,h*.98)}


def basin(add, p, _rng):
    r,h=p["radius"],p["height"]
    add("Vessel", "stone", lathe([(r*.68,0),(r*.79,h*.13),(r*.93,h*.61),(r,h*.92),(r*.97,h),
        (r*.86,h),(r*.84,h*.79),(r*.73,h*.5),(r*.43,h*.20),(.2,h*.17)],56))
    add("Water", "water", lathe([(r*.84,h*.77),(r*.84,h*.795)],64),False)
    return {"bottom":(0,0,0),"water":(0,0,h*.795)}


def hand(add, p, _rng):
    r,h = p["grip_radius"],p["grip_height"]
    add("Sleeve", "cloth", tube([(11,-129,h+23),(9,-86,h+14),(4,-55,h+9),(2,-35,h+5)],
                              [12,10.5,7.8,6.4],16),False)
    add("Cuff", "trim", tube([(3,-43,h+6),(3,-36,h+5),(2,-31,h+4)],[7.3,7.4,7],16),False)
    add("Palm", "glove", tube([(2,-34,h+4),(1,-26,h+4),(0,-r-5.2,h+3)],[5.5,6.2,5.5],16),False)
    for k,x in enumerate((-7.2,-2.6,2.2,7.0)):
        y=-sqrt(r*r-x*x)
        add(f"Finger{k}", "glove", tube([(x*.79,-r-6,h+5),(x,y-3.1,h+4),
              (x,y-1.95,h),(x,y-2.3,h-3.5)],[2.5,2.4,2,1.55],10),False)
    add("Thumb", "glove", tube([(6,-r-9,h+3),(10,-r-5,h+7),(12,-r*.68,h+5),(12,-r*.68,h+3)],
                               [2.9,2.8,2.3,1.9],10),False)
    return {"grip":(0,-r,h)}


def spout(add, p, _rng):
    length=p["length"]
    add("GutterLink", "metal", tube([(length,0,21),(length*.71,0,19),(length*.42,0,10),
          (8,0,8),(1,0,5),(0,0,0)],[4,4,4,3.8,3.7,3.6],14),False)
    add("Lip", "trim", lathe([(3.7,0),(4.4,0),(4.4,2.8),(3.7,2.8)],20,closed_profile=True),False)
    return {"nozzle":(0,0,0)}


def drop(add, p, _rng):
    r=p["radius"]
    add("Liquid", "water", lathe([(r*.20,0),(r*.78,r*.19),(r,r*.74),
                                 (r*.87,r*1.22),(r*.25,r*1.89),(r*.09,r*2.24)],14),False)
    return {}


def lantern(add, p, _rng):
    r,h=p["radius"],p["height"]
    add("Base", "metal", lathe([(r,0),(r,h*.10),(r*.85,h*.14),(r*.85,h*.20)],22),False)
    add("Diffuser", "light", lathe([(r*.70,h*.16),(r*.76,h*.44),(r*.69,h*.72)],18),False)
    add("Hood", "metal", lathe([(r*1.07,h*.69),(r*1.07,h*.75),(r*.75,h*.83),
                                (r*.39,h*.89),(r*.18,h)],30),False)
    for i in range(6):
        theta=i*pi/3
        points=[(r*.84*cos(theta),r*.84*sin(theta),h*z) for z in (.16,.47,.73)]
        add(f"Strut{i}", "metal", tube(points,[.9,1,1.1],6),False)
    return {"emitter":(0,0,h*.46)}


def pines(add, p, rng):
    for i in range(int(p["count"])):
        x = rng.uniform(-p["area_x"]/2,p["area_x"]/2)
        y = rng.uniform(-p["area_y"]/2,p["area_y"]/2)
        h=p["height"]*rng.uniform(.61,1.18)
        add(f"Trunk{i}", "bark", tube([(x,y,0),(x+h*.02,y,h*.59),(x+h*.035,y,h*.86)],
                                   [h*.026,h*.015,h*.005],9),False)
        for j in range(6):
            low=(.17+.127*j)*h
            r=h*(.218-.028*j)*rng.uniform(.79,1.15)
            s=19
            crown=lathe([(r*.18,low-h*.022),(.71*r,low-h*.015),(r,low+h*.021),
                         (r*.86,low+h*.071),(r*.65,low+h*.125),(r*.30,low+h*.193),
                         (r*.021,min(h*1.06,low+h*.28))],s)
            lobes=[rng.uniform(.71,1.21) for ring in range(s)]
            droop=[rng.uniform(-.027,.022)*h for ring in range(s)]
            tilt=rng.uniform(-.045,.045)*h
            crown["points"]=[(x+a*lobes[k%s]+tilt+h*.012*j,y+b*lobes[k%s],c+droop[k%s])
                          for k,(a,b,c) in enumerate(crown["points"])]
            add(f"Crown{i}_{j}", "leaf" if (i+j)%4 else "young", crown,False)
    return {}


def pine_canopies(add, p, rng):
    """Build split, tapered branches and curved needle sprays in world units."""
    for index in range(int(p["count"])):
        x = rng.uniform(-p["area_x"]/2,p["area_x"]/2)
        y = rng.uniform(-p["area_y"]/2,p["area_y"]/2)
        h = p["height"]*rng.uniform(.73,1.22)
        lean = rng.uniform(-.044,.044)*h
        trunk = tube([(x,y,-2),(x+lean*.34,y,h*.48),(x+lean,y,h)],
                     [h*.017,h*.0085,h*.001],9)
        add(f"CrownTrunk{index}", "bark", trunk,False)
        yaw = rng.uniform(0,2*pi)
        for band in range(9):
            height = .32+.073*band
            center = (x+lean*height,y,h*height)
            parts = {"bark": ([],[]), "leaf": ([],[]), "young": ([],[])}

            def extend(slot, shape):
                points, faces = parts[slot]
                offset = len(points)
                points.extend(shape["points"])
                faces.extend(tuple(i+offset for i in face) for face in shape["faces"])

            for arm in range(5):
                a = yaw+band*2.4+arm*2*pi/5+rng.uniform(-.24,.24)
                dx,dy = cos(a),sin(a)
                reach = h*(1-height)*.34*rng.uniform(.61,1.19)
                mid = (center[0]+.61*reach*dx,center[1]+.61*reach*dy,center[2]-reach*.09)
                tip = (center[0]+reach*dx,center[1]+reach*dy,center[2]+reach*.12)
                extend("bark",tube([center,mid,tip],[reach*.035,reach*.019,reach*.004],5))
                for along in (.32,.52,.72,.92):
                    for side in (-1,1):
                        span = reach*(1.16-along)*rng.uniform(.55,.90)
                        a_leaf = a+side*rng.uniform(.68,1.13)
                        ux,uy = cos(a_leaf),sin(a_leaf)
                        ox = center[0]+reach*along*dx
                        oy = center[1]+reach*along*dy
                        oz = center[2]+reach*(along**3-.48*along)*.16
                        vertices = []
                        for t,width_scale in ((0,.045),(.44,.24),(.78,.155),(1,.005)):
                            width = span*width_scale
                            arc = span*(.22*sin(pi*t)+.13*t)
                            px,py,pz = ox+span*t*ux,oy+span*t*uy,oz+arc
                            vertices.extend(((px+uy*width,py-ux*width,pz-width*.2),
                                             (px,py,pz+width*.62),
                                             (px-uy*width,py+ux*width,pz-width*.2)))
                        faces = [(i,i+1,i+4,i+3) for i in (0,1,3,4,6,7)]
                        shade = "young" if (band+arm+index)%7==0 else "leaf"
                        extend(shade,cage(vertices,faces))
            for slot,(points,faces) in parts.items():
                if points:
                    add(f"Crown{index}_{band}_{slot}",slot,cage(points,faces),False)
    return {}


def arcade(add, p, _rng):
    r, h, d, w=p["radius"],p["spring"],p["depth"],p["trim"]
    for side in (-1,1):
        y=side*(r+w*.50)
        add(f"Pillar{int(side>0)}", "stone", box((0,y,h/2),(d,w,h),2.5))
        add(f"Impost{int(side>0)}", "trim", box((0,y,h-2),(d+7,w+11,12),2.2))
    for i in range(11):
        t0=i*pi/11+.007
        t1=(i+1)*pi/11-.007
        pts=[(x, rr*cos(t), h+rr*sin(t)) for x in (-d/2,d/2)
             for rr,t in ((r,t0),(r+w,t0),(r+w,t1),(r,t1))]
        faces=[(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
        add(f"Voussoir{i:02}", "trim" if i in (4,5,6) else "stone",cage(pts,faces))
    return {"passage":(0,0,0)}


RECIPES = {
    "site.contoured_terrain": ("terrain", terrain, {"width":(600,18000),"depth":(600,18000),"relief":(0,800)}),
    "arch.plank_deck": ("structure",deck,{"width":(150,1600),"depth":(120,1400),"height":(8,140),"entry_width":(70,550)}),
    "arch.framed_room": ("structure",room,{"depth":(190,1600),"width":(340,1600),"front_height":(180,460),"rear_height":(220,500),"doorway":(80,220)}),
    "arch.standing_seam_shed": ("structure",roof,{"run":(140,1500),"width":(160,1500),"rise":(0,300)}),
    "site.flagstone_walk": ("terrain",walk,{"length":(110,1600),"width":(72,460),"bend":(-300,300)}),
    "prop.trestle_table": ("furniture",table,{"width":(48,380),"depth":(60,430),"height":(38,160)}),
    "prop.joinery_stool": ("furniture",joinery_stool,{"width":(22,70),"depth":(22,70),"height":(27,90),"seat_thickness":(1.5,8),"leg_width":(2.3,8)}),
    "prop.ceramic_bowl": ("vessel",bowl,{"radius":(7,40),"height":(5,30)}),
    "prop.stone_basin": ("vessel",basin,{"radius":(10,90),"height":(6,35)}),
    "actor.gloved_hand": ("performer",hand,{"grip_radius":(10,38),"grip_height":(5,35)}),
    "prop.rain_spout": ("fixture",spout,{"length":(16,210)}),
    "fx.rain_drop": ("effect",drop,{"radius":(.24,3)}),
    "prop.caged_lantern": ("fixture",lantern,{"radius":(5,28),"height":(12,70)}),
    "biome.clustered_pines": ("vegetation",pines,{"count":(1,26),"area_x":(10,3000),"area_y":(10,6500),"height":(100,1400)}),
    "arch.stone_arcade": ("structure",arcade,{"radius":(45,225),"spring":(75,320),"depth":(20,150),"trim":(14,65)}),
}


def understory_plants(emit, spec, rng):
    """Scatter rooted curved leaves from the authored clear ground zones."""
    from .context import number, vector

    count=spec["count"]
    if type(count) is not int or not 1 <= count <= 160:
        raise ValueError("Understory count must be 1..160 plants")
    zones=[]
    for bounds in spec["zones_cm"]:
        lo=vector(bounds[0],"understory minimum")
        hi=vector(bounds[1],"understory maximum")
        if not all(a<b for a,b in zip(lo[:2],hi[:2])) or lo[2]!=hi[2]:
            raise ValueError("Understory zones must describe level ground patches")
        zones.append((lo,hi))
    if not zones:
        raise ValueError("Provide at least one clear ground patch for understory")
    height=number(spec["height_cm"],"understory height",3,120)
    for j in range(count):
        lo,hi=zones[j%len(zones)]
        x,y,z = rng.uniform(lo[0],hi[0]),rng.uniform(lo[1],hi[1]),lo[2]
        foliage=spec["materials"][j%len(spec["materials"])]
        points,faces=[],[]
        for leaf in range(7):
            offset=len(points)
            angle=leaf*2*pi/7+rng.uniform(-.37,.37)
            ux,uy=cos(angle),sin(angle)
            span=height*rng.uniform(.64,1.31)
            rise=height*rng.uniform(.27,.83)
            for i in range(6):
                q=i/5
                reach=span*q
                lift=rise*sin(pi*q*.78)+rise*.27*q
                width=max(.12,span*.14*sin(pi*q)**.8)
                points.extend(((x+ux*reach+uy*width,y+uy*reach-ux*width,z+lift),
                               (x+ux*reach,y+uy*reach,z+lift+width*.43),
                               (x+ux*reach-uy*width,y+uy*reach+ux*width,z+lift)))
            for i in range(5):
                for edge in (0,1):
                    a=offset+i*3+edge
                    faces.append((a,a+1,a+4,a+3))
        emit(f"CrownGround{j:03}",foliage,cage(points,faces),False)
