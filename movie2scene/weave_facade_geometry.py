"""Parameterized façade parts in the Weave centimeter, Z-up coordinate system."""
from math import atan2, cos, degrees, pi, radians, sin, sqrt
from random import Random


def box(center, size, bevel, *, pitch=0):
    return {"type": "box", "center": center, "size": size, "bevel": bevel, "pitch": pitch}


def sweep(points, width, height):
    return {"type": "sweep", "points": points, "width": width, "height": height}


def array(shape, *axes):
    return {"type": "array", "shape": shape, "axes": axes}


def slab(profile, height, bevel):
    """Bevel the two rims of a convex XY profile and retain its authored bottom."""
    cx = sum(x for x, _ in profile) / len(profile)
    cy = sum(y for _, y in profile) / len(profile)
    vertices = []
    for z, inset in ((0, bevel), (bevel, 0), (height - bevel, 0), (height, bevel)):
        for x, y in profile:
            length = sqrt((x - cx) ** 2 + (y - cy) ** 2)
            factor = 1 - inset / length
            vertices.append((cx + (x - cx) * factor, cy + (y - cy) * factor, z))

    count = len(profile)
    faces = [list(reversed(range(count)))]
    for ring in range(3):
        base = ring * count
        for j in range(count):
            k = (j + 1) % count
            faces.append([base + j, base + k, base + count + k, base + count + j])
    faces.append(list(range(3 * count, 4 * count)))
    return {"type": "cage", "points": vertices, "faces": faces}


def tread_sector(inner, outer, start, end, z, depth=5):
    """A closed annular tread. Radial bevels preserve the open center."""
    b = 0.72
    profile = [(inner + b, 0), (outer - b, 0), (outer, b), (outer, depth - b),
               (outer - b, depth), (inner + b, depth), (inner, depth - b), (inner, b)]
    segments = 4
    points = []
    for i in range(segments + 1):
        angle = start + (end - start) * i / segments
        points.extend((r * cos(angle), r * sin(angle), z + h) for r, h in profile)

    size = len(profile)
    faces = [list(range(size))]
    for ring in range(segments):
        base = ring * size
        for j in range(size):
            k = (j + 1) % size
            faces.append([base + j, base + size + j, base + size + k, base + k])
    faces.append(list(reversed(range(segments * size, (segments + 1) * size))))
    return {"type": "cage", "points": points, "faces": faces}


def ground(add, p, _seed):
    add("terrain", "Grass", box((0, 0, 9), (p["width_cm"], p["depth_cm"], 18), 7))
    add("footpath", "PathStone", box((719, -216, 19.4), (322, 128, 2.8), 0.8))
    return []


def house(add, p, _seed):
    width, depth = p["width_cm"], p["depth_cm"]
    front, half = depth / 2, width / 2
    add("lower_porch", "Deck", box((front + 62, 0, 94), (124, width + 4, 22), 2.0))
    for side in (-1, 1):
        add(f"porch_support_{side + 1}", "Steel",
            box((front + 99, side * (half - 20), 45), (10, 12, 90), 0.75))
    for level, top in enumerate((105, 367), 1):
        add(f"floor_{level}", "Deck", box((0, 0, top - 9), (depth + 4, width, 18), 2))
        add(f"fascia_{level}", "Timber", box((front - 4, 0, top - 13), (12, width + 3, 19), 1.5))
        if level == 2:
            add("entry_landing", "Deck", box((front + 62, -216, top - 11), (124, 270, 22), 2))
            for j, y in enumerate((-349, -255, -161, -82), 1):
                add(f"landing_post_{j}", "Steel", box((front + 119, y, top + 45), (3.6, 3.6, 90), 0.45))
            for j, z in enumerate((top + 29, top + 55, top + 88), 1):
                add(f"landing_rail_{j}", "Steel", box((front + 119, -216, z), (2.8, 274, 2.8), 0.35))
        bottom = top + 4
        ceiling = 350 if level == 1 else 620
        height = ceiling - bottom
        z = (bottom + ceiling) / 2
        add(f"back_wall_{level}", "Timber", box((-front + 6, 0, z), (12, width, height), 0.8))
        for side in (-1, 1):
            add(f"side_{level}_{side + 1}", "Timber",
                box((0, side * (half - 5), z), (depth - 12, 10, height), 0.65))
            add(f"interior_{level}_{side + 1}", "Interior",
                box((-front + 30, side * width / 4, z - 15), (4, width / 2 - 18, height - 31), 0.5), False)

        bay = width / 4
        for j in range(4):
            y = (-1.5 + j) * bay
            add(f"face_pier_{level}_{j}", "Timber",
                box((front - 7, y - bay / 2 + 13, z), (15, 30, height), 1.0))
            # Warm interior recesses between independent dark aluminium frames.
            add(f"glazing_{level}_{j}", "Glazing",
                box((front - 18, y + 7, z - 1), (3, bay - 36, height - 18), 0.4), False)
            for k in (-1, 0, 1):
                add(f"mullion_{level}_{j}_{k + 1}", "Steel",
                    box((front - 9, y + 7 + k * (bay - 34) / 2, z), (6, 3.8, height - 7), 0.4))
        add(f"header_{level}", "Timber", box((front - 2, 0, ceiling - 6), (15, width, 14), 1.0))
        add(f"sill_{level}", "Steel", box((front - 5, 0, bottom + 2), (12, width, 3.5), 0.3))
    for i, x in enumerate((-front + 22, front - 24)):
        for j, y in enumerate((-half + 22, -42, half - 22)):
            add(f"foundation_{i}_{j}", "Concrete", box((x, y, 14), (30, 30, 28), 2.8))
            add(f"post_{i}_{j}", "Steel", box((x, y, 58), (12, 12, 72), 0.8))
    return []


def roof(add, p, seed):
    half = p["span_cm"] / 2
    length = p["length_cm"]
    rise = p["rise_cm"]
    pitch = degrees(atan2(rise, half))
    tile_step = half / p["tile_rows"]
    tile_width = length / p["tile_columns"]
    high_point = rise + 10

    for side in (-1, 1):
        key = "front" if side == 1 else "back"
        panel_pitch = side * pitch
        surface_z = lambda x, lift=0: high_point - abs(x) * rise / half + lift
        slope_run = sqrt(half ** 2 + rise ** 2)
        add(f"{key}_underlay", "Tile",
            box((side * half / 2, 0, surface_z(half / 2)), (slope_run + 4, length, 11), 1.8, pitch=panel_pitch))
        add(f"{key}_edge", "Deck",
            box((side * half, 0, 9), (14, length + 7, 16), 1.8))
        tile_x = side * (half - tile_step / 2)
        crown = Random(f"{seed}:Roof:{key}").uniform(0.9, 1.1)
        tile = box((tile_x, -length / 2 + tile_width / 2, surface_z(tile_x, 8)),
                   (tile_step * 1.23, tile_width * 0.96, 6.4 * crown), 1.65, pitch=panel_pitch)
        add(f"{key}_tiles", "Tile",
            array(tile, (p["tile_rows"], (-side * tile_step, 0, tile_step * rise / half)),
                  (p["tile_columns"], (0, tile_width, 0))), False)
        # Gable returns are solid profiles, not end-facing cards.
        for sign, label in ((-1, "negative"), (1, "positive")):
            y0 = sign * (length / 2 - 6)
            y1 = sign * (length / 2 - 13)
            points = [(0, y0, 8), (side * (half - 12), y0, 8), (0, y0, high_point - 5),
                      (0, y1, 8), (side * (half - 12), y1, 8), (0, y1, high_point - 5)]
            faces = [[0, 1, 2], [5, 4, 3], [1, 0, 3, 4], [2, 1, 4, 5], [0, 2, 5, 3]]
            if side * sign < 0:
                faces = [face[::-1] for face in faces]
            add(f"{key}_gable_{label}", "Timber", {"type": "cage", "points": points, "faces": faces})
    add("ridge", "Ridge", box((0, 0, high_point + 8), (20, length + 7, 12), 4.2))

    n = p["solar_panels"]
    panel_x = half * 0.47
    panel_z = high_point - panel_x * rise / half + 16
    spacing = min(length * 0.76 / n, 119.0)
    width = spacing - 6
    insert_z = panel_z + 3
    for j in range(n):
        y = (j - (n - 1) / 2) * spacing
        add(f"solar_{j + 1}_frame", "PanelGrid",
            box((panel_x, y, panel_z), (147, width, 6), 0.75, pitch=pitch), False)
        add(f"solar_{j + 1}_glass", "Solar",
            box((panel_x, y, insert_z), (140, width - 4, 3), 0.45, pitch=pitch), False)
        for k in (-1, 0, 1):
            dx = k * 32
            add(f"solar_{j + 1}_grid_{k + 1}", "PanelGrid",
                box((panel_x + dx, y, insert_z - dx * rise / half + 1.6),
                    (1.0, width - 6, 0.75), 0.13, pitch=pitch), False)
    return []


def balcony(add, p, _seed):
    projection, half_width = p["projection_cm"], p["half_width_cm"]
    angles = [-pi / 2 + i * pi / 40 for i in range(41)]
    rim = [(projection * cos(a), half_width * sin(a)) for a in angles]
    top = p["deck_cm"]
    add("curved_deck", "Deck", slab(rim, top, 2.0))
    fascia = [(x - 1.2 * cos(a), y - 1.2 * sin(a), top * 0.46)
              for (x, y), a in zip(rim, angles)]
    add("fascia_curve", "Timber", sweep(fascia, 3.0, 12), False)

    guard = p["rail_cm"]
    for j, h in enumerate((guard * 0.34, guard * 0.63, guard), 1):
        rail_pts = [(0.95*x, 0.98*y, top + h) for x, y in rim[:37]]
        add(f"rail_{j}", "Deck" if j == 3 else "Steel",
            sweep(rail_pts, 5.0 if j == 3 else 2.4, 4.4 if j == 3 else 2.4), False)
    for j, i in enumerate((*range(0, 36, 5), 36), 1):
        x, y = rim[i]
        add(f"post_{j}", "Steel",
            box((0.95*x, 0.98*y, top + guard / 2), (4.1, 4.1, guard), 0.45))
    return [(projection * 0.44, 0.0, top), (projection - 10, 0.0, top)]


def straight_stair(add, p, _seed):
    count = p["steps"]
    depth = p["run_cm"] / count
    width = p["width_cm"]
    points = []
    for j in range(count):
        h = p["rise_cm"] * (j + 1) / count
        x = p["run_cm"] - (j + 0.5) * depth
        add(f"riser_{j + 1:02}", "Timber", box((x, 0, (h - 2.4) / 2),
             (depth + 0.2, width - 3, h - 2.4), 0.58))
        add(f"tread_{j + 1:02}", "Deck", box((x + 0.65, 0, h - 1.45), (depth + 1.9, width, 2.90), 0.52))
        points.append((x, 0.0, h))

    for j in (0, count // 2, count - 1):
        x, _, h = points[j]
        add(f"rail_post_{j + 1}", "Steel", box((x, -width / 2 + 4, h + 44),
            (3.8, 3.8, 88), 0.45))
    for idx, lift in enumerate((30, 55, 88), 1):
        path = [(x, -width / 2 + 4, z + lift) for x, _, z in points]
        add(f"rail_{idx}", "Deck" if idx == 3 else "Steel", sweep(path, 4.4 if idx == 3 else 2.3, 3.0))
    return points


def spiral_stair(add, p, _seed):
    count = p["steps"]
    radius = p["radius_cm"]
    start = radians(p["start_deg"])
    span = radians(p["turn_deg"])
    increment = span / count
    rise = p["rise_cm"]
    base = p["base_height_cm"]
    top = base + rise + 10
    add("footing", "Concrete", box((0, 0, 10), (32, 32, 20), 2.6))
    add("central_post", "Steel", box((0, 0, (top + 18) / 2), (14, 14, top - 18), 3.1))
    points = []
    rail_path = []
    base_tread = tread_sector(12, radius, -increment * 0.49, increment * 0.49, 0)
    for j in range(count):
        angle = start + increment * (j + 0.5)
        z = base + rise * (j + 1) / count
        add(f"hub_{j + 1:02}", "Steel",
            box((10*cos(angle), 10*sin(angle), z - 3.55), (20, 20, 4.9), 1.0), False)
        add(f"tread_{j + 1:02}", "Deck", {
            "type": "transform", "shape": base_tread, "yaw": degrees(angle), "offset": (0, 0, z - 5),
        })
        point = (radius * 0.73 * cos(angle), radius * 0.73 * sin(angle), z)
        points.append(point)
        xr, yr = (radius - 4) * cos(angle), (radius - 4) * sin(angle)
        rail_path.append((xr, yr, z))
        if j % 2 == 0 or j == count - 1:
            add(f"rail_post_{j + 1:02}", "Steel", box((xr, yr, z + 46),
                (3.6, 3.6, 92), 0.42), False)
    for j, lift in enumerate((28, 57, 92), 1):
        add(f"helix_rail_{j}", "Deck" if j == 3 else "Steel",
            sweep([(x, y, z + lift) for x, y, z in rail_path], (2.2, 2.6, 4.4)[j - 1], 3.0), False)
    landings = []
    for name, point, y0, end_gap, top in (
        ("lower_landing", points[0], -133, 3, base + 8),
        ("upper_landing", points[-1], -173, 12, base + rise),
    ):
        x, y, _ = point
        y1 = y + end_gap
        thickness = min(18, top)
        landings.append((x, (y0 + y1) / 2, top))
        add(name, "Deck", box((x, (y0 + y1) / 2, top - thickness / 2),
            (82, y1 - y0, thickness), 1.8))
        if name == "lower_landing":
            height = top - thickness + 2
            joint_bottom = top - 4
            joint_top = point[2] - 3.7
            add("first_tread_seat", "Steel", box((x, y, (joint_bottom + joint_top) / 2),
                (12, 8, joint_top - joint_bottom), 0.46))
            for side in (-1, 1):
                add(f"landing_support_{side + 1}", "Steel",
                    box((x + side * 31, y1 - 13, height / 2), (7, 7, height), 0.7))
    return points + landings


# Exact type and capability matching. Limits bound cost and keep shape edits usable.
RECIPES = {
    "ground": ("site.facade_ground", ground, {"width_cm": (3000, 6500), "depth_cm": (3000, 6500)}),
    "house_shell": ("arch.timber_facade_bays", house, {"width_cm": (680, 800), "depth_cm": (460, 510)}),
    "gable_roof": ("arch.gable_tile_solar", roof, {"span_cm": (530, 625), "length_cm": (778, 880), "rise_cm": (105, 172),
        "tile_rows": (8, 16), "tile_columns": (30, 54), "solar_panels": (4, 8)}),
    "curved_balcony": ("arch.curved_timber_balcony", balcony, {"projection_cm": (100, 215),
        "half_width_cm": (242, 320), "deck_cm": (18, 26), "rail_cm": (83, 110)}),
    "straight_stair": ("arch.straight_timber_stair", straight_stair, {"steps": (6, 10),
        "rise_cm": (85, 145), "run_cm": (170, 255), "width_cm": (165, 240)}),
    "spiral_stair": ("arch.spiral_stair_with_post", spiral_stair, {"steps": (14, 20),
        "base_height_cm": (75, 130), "rise_cm": (225, 290), "radius_cm": (85, 115),
        "turn_deg": (265, 335), "start_deg": (-95, 15)}),
}
