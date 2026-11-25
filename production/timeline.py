"""Bake deterministic shot cameras and fixed-step FX into frame-addressable evidence."""

from math import dist, sin, tau

from .context import number, vector


def lerp(a, b, fraction):
    return [x + (y - x) * fraction for x, y in zip(a, b)]


def smooth(t):
    t = min(1, max(0, t))
    return t * t * (3 - 2*t)


def bake(project, assembly):
    doc = project.doc
    fps = doc["profile"]["fps"]
    ticks = fps * 8
    last = sum(shot["frame_count"] for shot in doc["shots"])
    placement = doc["action"].get("placement")
    droplet = doc["action"].get("droplet")
    events = []
    physics = {"tick_rate": ticks, "placement": None, "droplet": None}
    sockets = assembly["objects"]
    if placement:
        bowl, hand, table = (placement[k] for k in ("bowl", "hand", "support"))
        initial = vector(placement["entry_offset_cm"], "placement entry")
        exit_pos = vector(placement["exit_offset_cm"], "placement exit")
        enter, settle, exit_frame = (placement[k] for k in ("enter_frame", "settle_frame", "retract_end_frame"))
        if not all(type(x) is int for x in (enter, settle, exit_frame)) or not 0 <= enter < settle < exit_frame < last:
            raise ValueError("Placement cue ordering or range is invalid")
        if initial[2] < 0 or exit_pos[2] < 0:
            raise ValueError("Hand and bowl approaches must stay above the tabletop")
        base = sockets[bowl]["sockets"]["base"]
        grip_gap = dist(sockets[bowl]["sockets"]["grip"], sockets[hand]["sockets"]["grip"])
        top = sockets[table]["sockets"]["top"]
        if abs(top[2] - base[2]) > .01 or grip_gap > .02:
            raise ValueError("Grasp or table rest pose misaligned in Weave context")
        events.append({"id": "CeramicContact", "kind": "ceramic", "tick": settle*8,
                       "time_s": settle/fps, "position_cm": base})
        physics["placement"] = {"bowl": bowl, "hand": hand, "table": table,
                                "base_cm": base, "support_z_cm": top[2],
                                "grip_gap_cm": grip_gap, "settle_frame": settle}

    if droplet:
        drop_name, basin, spout = (droplet[k] for k in ("drop", "basin", "spout"))
        release = droplet["release_frame"]
        if type(release) is not int or not 0 <= release < last:
            raise ValueError("Droplet release must be a frame inside the cut")
        gravity = number(droplet["gravity_cm_s2"], "gravity", 1, 5000)
        hit = sockets[basin]["sockets"]["water"]
        nozzle = sockets[spout]["sockets"]["nozzle"]
        origin = sockets[drop_name]["position_cm"]
        if dist(hit, origin) > .005 or dist(hit[:2], nozzle[:2]) > .005 or nozzle[2] <= hit[2]:
            raise ValueError("Droplet origin, nozzle and water must agree on a vertical impact path")
        z, velocity = nozzle[2], 0.0
        drop_states = {release*8: z}
        for tick in range(release*8+1, last*8):
            before = z
            velocity -= gravity / ticks
            z += velocity / ticks
            if z <= hit[2]:
                fraction = (before-hit[2]) / (before-z)
                hit_time = (tick-1+fraction) / ticks
                events.append({"id": "WaterImpact", "kind": "drip", "tick": tick, "time_s": hit_time,
                               "position_cm": hit, "speed_cm_s": abs(velocity)})
                physics["droplet"] = {"object": drop_name, "basin": basin, "hit_tick": tick,
                                      "release_frame": release, "hit_cm": hit, "nozzle_cm": nozzle,
                                      "last_above_cm": before, "integrator": "semi_implicit_euler"}
                break
            drop_states[tick] = z
        if physics["droplet"] is None:
            raise ValueError("Droplet misses the water before the cut ends")

    world = None
    if "world" in doc:
        from .world import flash_at, plan_world

        world = plan_world(project)
        for flash in world["flash_cues"]:
            if flash["thunder_inside_cut"]:
                events.append({"id":flash["id"]+"Thunder","kind":"thunder","time_s":flash["thunder_time_s"],
                               "tick":round(flash["thunder_time_s"]*ticks),"position_cm":flash["origin_cm"],
                               "source_event":flash["id"],"distance_m":flash["distance_m"]})
    frames = []
    for shot in doc["shots"]:
        first, count = shot["start_frame"], shot["frame_count"]
        for idx in range(first, first+count):
            t = idx/fps
            u = smooth((idx-first)/(count-1))
            offsets, hidden, contacts = {}, [], {}
            if placement:
                if idx < enter:
                    hidden.extend((bowl, hand))
                elif idx <= settle:
                    mix = smooth((idx-enter)/(settle-enter))
                    p = lerp(initial, [0,0,0], mix)
                    offsets[bowl], offsets[hand] = p, p
                    contacts["grip_gap_cm"] = grip_gap
                    contacts["bowl_support_gap_cm"] = p[2]
                else:
                    contacts["bowl_support_gap_cm"] = 0
                    if idx >= exit_frame:
                        hidden.append(hand)
                    else:
                        offsets[hand] = lerp([0,0,0], exit_pos, smooth((idx-settle)/(exit_frame-settle)))
            water_age = -1
            if droplet:
                z = drop_states.get(idx*8)
                if z is None:
                    hidden.append(drop_name)
                else:
                    offsets[drop_name] = [0,0,z-origin[2]]
                if t >= hit_time:
                    water_age = t-hit_time
            frames.append({
                "frame": idx, "shot": shot["id"], "time_s": t,
                "eye_cm": lerp(shot["eye_from_cm"], shot["eye_to_cm"], u),
                "look_cm": lerp(shot["look_from_cm"], shot["look_to_cm"], u),
                "fov": shot["fov_deg"], "offsets_cm": offsets,
                "hidden": hidden, "water_age_s": water_age,
                "gust": 0.8 + 0.19*sin(t*tau*.63) + .1*sin(t*tau*1.31),
                "contacts": contacts,
            })
    result = {"fps": fps, "frame_count": last, "physics": physics,
              "events": sorted(events, key=lambda e: e["time_s"]), "frames": frames}
    if world is not None:
        result["world"] = world
        for frame in frames:
            frame["world_flash"] = flash_at(world["flash_cues"],frame["time_s"])
    return result
