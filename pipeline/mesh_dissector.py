#!/usr/bin/env python3
"""
pipeline/mesh_dissector.py — Pure-Python GLB 2.0 / OBJ 3D Geometric Dissector (Phase 3)

Capabilities:
  - Pure struct+json+numpy GLB 2.0 & OBJ reader (meshes, transforms, materials, skins)
  - Dual-coordinate normalization: WebGL2 (m, +Y up) & Oriverse Weave (cm, +Z up, bottom_center)
  - 16-Slice cross-section analyzer, bilateral symmetry & CoM support margin
  - Automatic procedural primitive classifier (meshLathe / bevelBox / tube / surfaceNets)
  - Connected-component repeating array detector
  - Bidirectional 3D Chamfer Distance & Voxel Occupancy IoU (scipy.spatial.cKDTree)
  - 4-View Orthographic Blueprint Sheet renderer (Front / Side / Top / Iso)
"""

from __future__ import annotations

import json
import math
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, minimum_spanning_tree
from scipy.spatial import cKDTree

GLTF_COMP_DTYPES = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
GLTF_TYPE_COUNTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


@dataclass
class SubMesh:
    name: str
    material_name: str
    base_color_rgba: List[float]
    vertices: np.ndarray  # (N, 3) float32
    indices: np.ndarray   # (M, 3) int32
    normals: np.ndarray   # (N, 3) float32
    joint_names: List[str] = field(default_factory=list)


def _quat_to_mat4(q: Sequence[float]) -> np.ndarray:
    x, y, z, w = [float(v) for v in q]
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return np.array(
        [
            [1.0 - 2.0 * (yy + zz), 2.0 * (xy - wz), 2.0 * (xz + wy), 0.0],
            [2.0 * (xy + wz), 1.0 - 2.0 * (xx + zz), 2.0 * (yz - wx), 0.0],
            [2.0 * (xz - wy), 2.0 * (yz + wx), 1.0 - 2.0 * (xx + yy), 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )


def _node_local_matrix(node: Dict[str, Any]) -> np.ndarray:
    if "matrix" in node:
        return np.asarray(node["matrix"], dtype=np.float64).reshape(4, 4).T
    M = np.eye(4, dtype=np.float64)
    if "scale" in node:
        sx, sy, sz = [float(v) for v in node["scale"]]
        M = np.diag([sx, sy, sz, 1.0]) @ M
    if "rotation" in node:
        M = _quat_to_mat4(node["rotation"]) @ M
    if "translation" in node:
        tx, ty, tz = [float(v) for v in node["translation"]]
        T = np.eye(4, dtype=np.float64)
        T[:3, 3] = [tx, ty, tz]
        M = T @ M
    return M


def _read_accessor(gltf: Dict[str, Any], bin_blob: bytes, acc_idx: int) -> np.ndarray:
    acc = gltf["accessors"][acc_idx]
    bv_idx = acc.get("bufferView")
    count = int(acc["count"])
    comp_type = int(acc["componentType"])
    dtype = GLTF_COMP_DTYPES[comp_type]
    n_comp = GLTF_TYPE_COUNTS[acc["type"]]
    if bv_idx is None:
        return np.zeros((count, n_comp) if n_comp > 1 else (count,), dtype=np.float32)

    bv = gltf["bufferViews"][bv_idx]
    bv_off = int(bv.get("byteOffset", 0))
    acc_off = int(acc.get("byteOffset", 0))
    elem_bytes = np.dtype(dtype).itemsize * n_comp
    stride = int(bv.get("byteStride") or elem_bytes)
    start = bv_off + acc_off

    if stride == elem_bytes:
        arr = np.frombuffer(bin_blob, dtype=dtype, count=count * n_comp, offset=start)
        if n_comp > 1:
            arr = arr.reshape(count, n_comp)
    else:
        rows = []
        for i in range(count):
            off = start + i * stride
            rows.append(np.frombuffer(bin_blob, dtype=dtype, count=n_comp, offset=off))
        arr = np.vstack(rows) if n_comp > 1 else np.concatenate(rows)

    if acc.get("normalized", False) and np.issubdtype(dtype, np.integer):
        info = np.iinfo(dtype)
        if np.issubdtype(dtype, np.signedinteger):
            arr = np.maximum(arr.astype(np.float32) / float(info.max), -1.0)
        else:
            arr = arr.astype(np.float32) / float(info.max)
    return arr.copy()


def _compute_vertex_normals(verts: np.ndarray, faces: np.ndarray) -> np.ndarray:
    norms = np.zeros_like(verts, dtype=np.float32)
    if len(faces) == 0 or len(verts) == 0:
        norms[:, 1] = 1.0
        return norms
    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    np.add.at(norms, faces[:, 0], fn)
    np.add.at(norms, faces[:, 1], fn)
    np.add.at(norms, faces[:, 2], fn)
    lens = np.linalg.norm(norms, axis=1, keepdims=True)
    norms = np.where(lens > 1e-8, norms / np.maximum(lens, 1e-8), np.array([[0.0, 1.0, 0.0]], dtype=np.float32))
    return norms.astype(np.float32)


def read_gltf_source(path: Path) -> Tuple[Dict[str, Any], bytes, List[Path]]:
    """Read a binary GLB or locally downloaded glTF with a single geometry buffer."""
    raw = path.read_bytes()
    if path.suffix.lower()==".gltf":
        gltf_json = json.loads(raw.decode("utf-8-sig"))
        buffers = gltf_json.get("buffers",[])
        if len(buffers)!=1:
            raise ValueError("External glTF requires one local geometry buffer")
        uri = Path(buffers[0]["uri"])
        root = path.resolve().parent
        buffer = (root/uri).resolve()
        if uri.is_absolute() or ":" in str(uri) or not buffer.is_relative_to(root):
            raise ValueError("glTF geometry must be a local relative file")
        data = buffer.read_bytes()
        if len(data)!=buffers[0]["byteLength"]:
            raise ValueError("glTF geometry buffer length differs from the declaration")
        return gltf_json,data,[buffer]
    if len(raw)<20 or struct.unpack_from("<4sII",raw)!=(b"glTF",2,len(raw)):
        raise ValueError(f"Not a valid binary GLB 2.0 file: {path}")
    pos = 12
    gltf_json: Optional[Dict[str, Any]] = None
    bin_blob = b""
    while pos+8<=len(raw):
        chunk_len, chunk_type = struct.unpack_from("<II",raw,pos)
        pos += 8
        if pos+chunk_len>len(raw):
            raise ValueError("Truncated GLB chunk")
        chunk_data = raw[pos:pos+chunk_len]
        pos += chunk_len
        if chunk_type==0x4E4F534A:
            gltf_json = json.loads(chunk_data.decode("utf-8"))
        elif chunk_type==0x004E4942:
            bin_blob = chunk_data
    if gltf_json is None or pos!=len(raw):
        raise ValueError(f"Missing JSON chunk or invalid GLB length: {path}")
    return gltf_json,bin_blob,[]


def load_glb_arrays(path: Path) -> List[SubMesh]:
    gltf_json, bin_blob, _ = read_gltf_source(path)

    nodes = gltf_json.get("nodes", [])
    meshes = gltf_json.get("meshes", [])
    materials = gltf_json.get("materials", [])
    skins = gltf_json.get("skins", [])

    # Accumulate node world transforms
    world_mats = [np.eye(4, dtype=np.float64) for _ in nodes]
    has_parent = [False] * len(nodes)
    for n in nodes:
        for ch in n.get("children", []):
            has_parent[ch] = True

    def _dfs(idx: int, parent_m: np.ndarray) -> None:
        m = parent_m @ _node_local_matrix(nodes[idx])
        world_mats[idx] = m
        for ch in nodes[idx].get("children", []):
            _dfs(ch, m)

    scenes = gltf_json.get("scenes", [])
    roots = scenes[gltf_json.get("scene", 0)].get("nodes", []) if scenes else [i for i, hp in enumerate(has_parent) if not hp]
    for r in roots:
        _dfs(r, np.eye(4, dtype=np.float64))

    out: List[SubMesh] = []
    visited_mesh_nodes = False
    for n_idx, node in enumerate(nodes):
        if "mesh" not in node:
            continue
        visited_mesh_nodes = True
        mesh_obj = meshes[node["mesh"]]
        m_name = mesh_obj.get("name") or node.get("name") or f"mesh_{node['mesh']}"
        M = world_mats[n_idx]
        # Skinned meshes in MetaPerson GLBs store mesh vertices in armature space
        joint_names: List[str] = []
        if "skin" in node:
            sk = skins[node["skin"]]
            joint_names = [nodes[j].get("name", f"joint_{j}") for j in sk.get("joints", [])]
            # Still respect node scale/transform if non-skinned ancestor transformed it cleanly
        R3 = M[:3, :3]
        t3 = M[:3, 3]
        inv_R3_T = np.linalg.inv(R3).T if abs(np.linalg.det(R3)) > 1e-8 else np.eye(3)

        for p_idx, prim in enumerate(mesh_obj.get("primitives", [])):
            attrs = prim.get("attributes", {})
            if "POSITION" not in attrs:
                continue
            verts = _read_accessor(gltf_json, bin_blob, attrs["POSITION"]).astype(np.float64)
            verts = (verts @ R3.T) + t3[None, :]
            if "indices" in prim:
                ind_flat = _read_accessor(gltf_json, bin_blob, prim["indices"]).astype(np.int32).ravel()
            else:
                ind_flat = np.arange(len(verts), dtype=np.int32)
            n_tri = len(ind_flat) // 3
            faces = ind_flat[: n_tri * 3].reshape(-1, 3)

            if "NORMAL" in attrs:
                norms = _read_accessor(gltf_json, bin_blob, attrs["NORMAL"]).astype(np.float64)
                norms = norms @ inv_R3_T.T
                nl = np.linalg.norm(norms, axis=1, keepdims=True)
                norms = np.where(nl > 1e-8, norms / np.maximum(nl, 1e-8), np.array([[0.0, 1.0, 0.0]]))
            else:
                norms = _compute_vertex_normals(verts.astype(np.float32), faces)

            mat_name = "default_material"
            base_col = [0.65, 0.65, 0.65, 1.0]
            if "material" in prim and prim["material"] < len(materials):
                mat_d = materials[prim["material"]]
                mat_name = mat_d.get("name", f"mat_{prim['material']}")
                pbr = mat_d.get("pbrMetallicRoughness", {})
                if "baseColorFactor" in pbr:
                    base_col = [float(c) for c in pbr["baseColorFactor"]]

            sub_name = m_name if len(mesh_obj.get("primitives", [])) == 1 else f"{m_name}_p{p_idx}"
            out.append(
                SubMesh(
                    name=sub_name,
                    material_name=mat_name,
                    base_color_rgba=base_col,
                    vertices=verts.astype(np.float32),
                    indices=faces.astype(np.int32),
                    normals=norms.astype(np.float32),
                    joint_names=joint_names,
                )
            )

    if not visited_mesh_nodes and meshes:
        for m_idx, mesh_obj in enumerate(meshes):
            for p_idx, prim in enumerate(mesh_obj.get("primitives", [])):
                attrs = prim.get("attributes", {})
                if "POSITION" not in attrs:
                    continue
                verts = _read_accessor(gltf_json, bin_blob, attrs["POSITION"]).astype(np.float32)
                faces = _read_accessor(gltf_json, bin_blob, prim["indices"]).astype(np.int32).reshape(-1, 3)
                norms = _compute_vertex_normals(verts, faces)
                out.append(SubMesh(f"mesh_{m_idx}_p{p_idx}", "default", [0.65, 0.65, 0.65, 1.0], verts, faces, norms))
    return out


def load_obj_arrays(path: Path) -> List[SubMesh]:
    verts: List[List[float]] = []
    norms: List[List[float]] = []
    groups: Dict[str, List[List[int]]] = {}
    cur_grp = path.stem
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        toks = s.split()
        if toks[0] == "v" and len(toks) >= 4:
            verts.append([float(toks[1]), float(toks[2]), float(toks[3])])
        elif toks[0] == "vn" and len(toks) >= 4:
            norms.append([float(toks[1]), float(toks[2]), float(toks[3])])
        elif toks[0] in ("o", "g", "usemtl") and len(toks) >= 2:
            cur_grp = toks[1]
        elif toks[0] == "f" and len(toks) >= 4:
            poly = [int(t.split("/")[0]) - 1 for t in toks[1:]]
            for k in range(1, len(poly) - 1):
                groups.setdefault(cur_grp, []).append([poly[0], poly[k], poly[k + 1]])
    v_arr = np.asarray(verts, dtype=np.float32)
    out: List[SubMesh] = []
    for gname, flist in groups.items():
        f_arr = np.asarray(flist, dtype=np.int32)
        n_arr = _compute_vertex_normals(v_arr, f_arr)
        out.append(SubMesh(gname, gname, [0.65, 0.65, 0.65, 1.0], v_arr, f_arr, n_arr))
    return out


_PLY_SCALAR_MAP: Dict[str, Tuple[str, int]] = {
    "char": ("b", 1), "int8": ("b", 1),
    "uchar": ("B", 1), "uint8": ("B", 1),
    "short": ("h", 2), "int16": ("h", 2),
    "ushort": ("H", 2), "uint16": ("H", 2),
    "int": ("i", 4), "int32": ("i", 4),
    "uint": ("I", 4), "uint32": ("I", 4),
    "float": ("f", 4), "float32": ("f", 4),
    "double": ("d", 8), "float64": ("d", 8),
}


def load_ply_arrays(path: Path) -> List[SubMesh]:
    """Pure-Python ASCII and binary_little_endian PLY reader (meshes & point clouds)."""
    raw = path.read_bytes()
    hdr_end = raw.find(b"end_header")
    if hdr_end < 0:
        raise ValueError(f"Invalid PLY file (missing end_header): {path}")
    nl_pos = raw.find(b"\n", hdr_end)
    if nl_pos < 0:
        raise ValueError(f"Malformed PLY header termination: {path}")
    header_txt = raw[:nl_pos].decode("ascii", errors="ignore")
    body = raw[nl_pos + 1 :]

    fmt = "ascii"
    elements: List[Dict[str, Any]] = []
    cur_el: Optional[Dict[str, Any]] = None
    for line in header_txt.splitlines():
        s = line.strip()
        if not s or s.startswith("comment") or s.startswith("obj_info"):
            continue
        toks = s.split()
        if toks[0] == "format" and len(toks) >= 2:
            fmt = toks[1]
        elif toks[0] == "element" and len(toks) >= 3:
            cur_el = {"name": toks[1], "count": int(toks[2]), "props": []}
            elements.append(cur_el)
        elif toks[0] == "property" and cur_el is not None:
            if toks[1] == "list" and len(toks) >= 5:
                cur_el["props"].append({"kind": "list", "count_type": toks[2], "item_type": toks[3], "name": toks[4]})
            elif len(toks) >= 3:
                cur_el["props"].append({"kind": "scalar", "dtype": toks[1], "name": toks[2]})

    verts = np.zeros((0, 3), dtype=np.float32)
    norms: Optional[np.ndarray] = None
    colors: Optional[np.ndarray] = None
    faces_list: List[List[int]] = []

    if fmt == "ascii":
        lines = body.decode("utf-8", errors="ignore").splitlines()
        li = 0
        for el in elements:
            cnt = el["count"]
            if el["name"] == "vertex":
                pnames = [p["name"] for p in el["props"]]
                idx_map = {n: k for k, n in enumerate(pnames)}
                v_rows, n_rows, c_rows = [], [], []
                has_n = all(k in idx_map for k in ("nx", "ny", "nz"))
                has_c = all(k in idx_map for k in ("red", "green", "blue"))
                for _ in range(cnt):
                    while li < len(lines) and not lines[li].strip():
                        li += 1
                    if li >= len(lines):
                        break
                    toks = lines[li].split()
                    li += 1
                    v_rows.append([float(toks[idx_map["x"]]), float(toks[idx_map["y"]]), float(toks[idx_map["z"]])])
                    if has_n:
                        n_rows.append([float(toks[idx_map["nx"]]), float(toks[idx_map["ny"]]), float(toks[idx_map["nz"]])])
                    if has_c:
                        c_rows.append([float(toks[idx_map["red"]]), float(toks[idx_map["green"]]), float(toks[idx_map["blue"]])])
                verts = np.asarray(v_rows, dtype=np.float32) if v_rows else np.zeros((0, 3), dtype=np.float32)
                if n_rows:
                    norms = np.asarray(n_rows, dtype=np.float32)
                if c_rows:
                    colors = np.asarray(c_rows, dtype=np.float32)
            elif el["name"] == "face":
                for _ in range(cnt):
                    while li < len(lines) and not lines[li].strip():
                        li += 1
                    if li >= len(lines):
                        break
                    toks = lines[li].split()
                    li += 1
                    k = int(toks[0])
                    poly = [int(toks[1 + j]) for j in range(k)]
                    for j in range(1, len(poly) - 1):
                        faces_list.append([poly[0], poly[j], poly[j + 1]])
            else:
                li += cnt
    elif fmt in ("binary_little_endian", "binary_big_endian"):
        endian = "<" if fmt == "binary_little_endian" else ">"
        pos = 0
        for el in elements:
            cnt = el["count"]
            all_scalar = all(p["kind"] == "scalar" for p in el["props"])
            if el["name"] == "vertex" and all_scalar:
                np_fields = [(p["name"], endian + _PLY_SCALAR_MAP[p["dtype"]][0]) for p in el["props"]]
                v_dtype = np.dtype(np_fields)
                arr = np.frombuffer(body, dtype=v_dtype, count=cnt, offset=pos)
                pos += cnt * v_dtype.itemsize
                verts = np.column_stack([arr["x"], arr["y"], arr["z"]]).astype(np.float32)
                names_set = set(arr.dtype.names or ())
                if {"nx", "ny", "nz"}.issubset(names_set):
                    norms = np.column_stack([arr["nx"], arr["ny"], arr["nz"]]).astype(np.float32)
                if {"red", "green", "blue"}.issubset(names_set):
                    colors = np.column_stack([arr["red"], arr["green"], arr["blue"]]).astype(np.float32)
            elif el["name"] == "face":
                for _ in range(cnt):
                    poly: Optional[List[int]] = None
                    for p in el["props"]:
                        if p["kind"] == "list":
                            cfmt, csz = _PLY_SCALAR_MAP[p["count_type"]]
                            ifmt, isz = _PLY_SCALAR_MAP[p["item_type"]]
                            n_idx = struct.unpack_from(endian + cfmt, body, pos)[0]
                            pos += csz
                            if p["name"] in ("vertex_indices", "vertex_index") and n_idx >= 3:
                                poly = list(struct.unpack_from(endian + ifmt * n_idx, body, pos))
                            pos += isz * n_idx
                        else:
                            _, ssz = _PLY_SCALAR_MAP[p["dtype"]]
                            pos += ssz
                    if poly is not None:
                        for j in range(1, len(poly) - 1):
                            faces_list.append([poly[0], poly[j], poly[j + 1]])
            elif all_scalar:
                stride = sum(_PLY_SCALAR_MAP[p["dtype"]][1] for p in el["props"])
                pos += cnt * stride
            else:
                for _ in range(cnt):
                    for p in el["props"]:
                        if p["kind"] == "list":
                            cfmt, csz = _PLY_SCALAR_MAP[p["count_type"]]
                            _, isz = _PLY_SCALAR_MAP[p["item_type"]]
                            n_item = struct.unpack_from(endian + cfmt, body, pos)[0]
                            pos += csz + isz * n_item
                        else:
                            pos += _PLY_SCALAR_MAP[p["dtype"]][1]
    else:
        raise ValueError(f"Unsupported PLY format '{fmt}' in {path}")

    f_arr = np.asarray(faces_list, dtype=np.int32) if faces_list else np.zeros((0, 3), dtype=np.int32)
    if norms is None or len(norms) != len(verts):
        if len(f_arr) > 0:
            norms = _compute_vertex_normals(verts, f_arr)
        else:
            norms = np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float32), (len(verts), 1))

    base_col = [0.65, 0.65, 0.65, 1.0]
    if colors is not None and len(colors) > 0:
        if colors.max() > 1.5:
            colors = colors / 255.0
        mc = np.clip(colors.mean(axis=0), 0.0, 1.0)
        base_col = [float(mc[0]), float(mc[1]), float(mc[2]), 1.0]

    return [SubMesh(path.stem, path.stem, base_col, verts, f_arr, norms)]


def load_mesh_arrays(path: Path) -> List[SubMesh]:
    suf = path.suffix.lower()
    if suf in {".glb",".gltf"}:
        return load_glb_arrays(path)
    if suf == ".obj":
        return load_obj_arrays(path)
    if suf == ".ply":
        return load_ply_arrays(path)
    raise ValueError(f"Unsupported mesh extension '{path.suffix}' (expected .glb, .gltf, .obj, or .ply)")


def _detect_repeating_clusters(verts: np.ndarray, faces: np.ndarray, max_check_verts: int = 12000) -> Dict[str, Any]:
    """Detects disconnected mesh components and checks for repeating modular sizes."""
    n_v = len(verts)
    if n_v == 0 or len(faces) == 0 or n_v > max_check_verts:
        return {"component_count": 1, "repeating_groups": 0}

    adj: List[List[int]] = [[] for _ in range(n_v)]
    for a, b, c in faces:
        ia, ib, ic = int(a), int(b), int(c)
        adj[ia].extend((ib, ic))
        adj[ib].extend((ia, ic))
        adj[ic].extend((ia, ib))

    visited = np.zeros(n_v, dtype=bool)
    comp_boxes: List[Tuple[np.ndarray, np.ndarray]] = []
    for i in range(n_v):
        if visited[i]:
            continue
        stack = [i]
        visited[i] = True
        comp = []
        while stack:
            u = stack.pop()
            comp.append(u)
            for v in adj[u]:
                if not visited[v]:
                    visited[v] = True
                    stack.append(v)
        if len(comp) >= 8:
            pts = verts[np.asarray(comp, dtype=np.int32)]
            ext = pts.max(axis=0) - pts.min(axis=0)
            cen = 0.5 * (pts.max(axis=0) + pts.min(axis=0))
            comp_boxes.append((np.sort(ext), cen))

    rep_groups = 0
    used = [False] * len(comp_boxes)
    for i in range(len(comp_boxes)):
        if used[i]:
            continue
        sz_i = comp_boxes[i][0]
        matches = 1
        for j in range(i + 1, len(comp_boxes)):
            if used[j]:
                continue
            sz_j = comp_boxes[j][0]
            rel_diff = float(np.linalg.norm(sz_i - sz_j) / max(float(np.linalg.norm(sz_i)), 1e-4))
            if rel_diff < 0.15:
                used[j] = True
                matches += 1
        if matches >= 2:
            rep_groups += 1
    return {"component_count": len(comp_boxes), "repeating_groups": rep_groups}


def _analyze_submesh_slices(verts: np.ndarray, n_slices: int = 16) -> List[Dict[str, Any]]:
    ymin, ymax = float(verts[:, 1].min()), float(verts[:, 1].max())
    h = max(ymax - ymin, 1e-4)
    slices: List[Dict[str, Any]] = []
    for s in range(n_slices):
        y0 = ymin + (s / n_slices) * h
        y1 = ymin + ((s + 1) / n_slices) * h
        mask = (verts[:, 1] >= y0) & (verts[:, 1] <= y1 + (1e-5 if s == n_slices - 1 else 0.0))
        pts = verts[mask]
        if len(pts) < 3:
            # Expand slightly around slice midpoint
            ym = 0.5 * (y0 + y1)
            idx = np.argsort(np.abs(verts[:, 1] - ym))[: max(3, min(12, len(verts)))]
            pts = verts[idx]
        cx = float(pts[:, 0].mean())
        cz = float(pts[:, 2].mean())
        rx = float(max(0.002, 0.5 * (pts[:, 0].max() - pts[:, 0].min())))
        rz = float(max(0.002, 0.5 * (pts[:, 2].max() - pts[:, 2].min())))
        circ = float(min(rx, rz) / max(rx, rz, 1e-4))
        slices.append(
            {
                "slice": s,
                "y_m": round(0.5 * (y0 + y1), 5),
                "y_cm": round(50.0 * (y0 + y1), 2),
                "cx_m": round(cx, 5),
                "cz_m": round(cz, 5),
                "rx_m": round(rx, 5),
                "rz_m": round(rz, 5),
                "circularity": round(circ, 4),
            }
        )
    return slices


def screen_space_lod_segments(
    size_m: Sequence[float],
    ref_dist_m: float = 2.2,
    fov_deg: float = 45.0,
    viewport_px: int = 640,
    max_face_area_px2: float = 16.0,
) -> Dict[str, Any]:
    """
    Screen-space projected-area LOD segment allocator inspired by OpenMVS RefineMesh (--max-face-area).
    Allocates higher tessellation to close/large silhouette geometry while staying lightweight on iGPU.
    """
    dims = sorted(max(float(d), 1e-4) for d in size_m[:3])
    max_dim, mid_dim = dims[2], dims[1]
    focal_px = 0.5 * float(viewport_px) / math.tan(math.radians(float(fov_deg)) * 0.5)
    scale = focal_px / max(float(ref_dist_m), 0.25)
    proj_px = max_dim * scale
    proj_area = (max_dim * mid_dim) * (scale ** 2)
    density = math.sqrt(16.0 / max(float(max_face_area_px2), 1.0))

    lathe_seg = int(np.clip(round((proj_px / 9.0) * density), 12, 48))
    if lathe_seg % 2 == 1:
        lathe_seg += 1
    sweep_rad = int(np.clip(round((proj_px / 18.0) * density), 8, 24))
    sweep_path = int(np.clip(round((proj_px / 14.0) * density), 8, 20))
    bevel_seg = 4 if proj_px > 180.0 else 3

    return {
        "proj_max_px": round(proj_px, 1),
        "proj_area_px2": round(proj_area, 1),
        "lathe_segments": lathe_seg,
        "sweep_radial_segments": sweep_rad,
        "sweep_path_samples": sweep_path,
        "bevel_segments": bevel_seg,
    }


def _extract_mesh_topology(verts: np.ndarray, faces: np.ndarray) -> Dict[str, Any]:
    """
    Shared vectorized half-edge/adjacency extractor used by Taubin clean, sharp-edge detection,
    and curvature maps. Filters degenerate faces and builds unique undirected edge tables.
    """
    n_v = len(verts)
    if n_v == 0 or len(faces) == 0:
        empty_i = np.zeros(0, dtype=np.int32)
        return {
            "faces": np.zeros((0, 3), dtype=np.int32),
            "face_normals": np.zeros((0, 3), dtype=np.float32),
            "face_areas": np.zeros(0, dtype=np.float64),
            "unique_u": empty_i,
            "unique_v": empty_i,
            "boundary_u": empty_i,
            "boundary_v": empty_i,
            "shared_u": empty_i,
            "shared_v": empty_i,
            "shared_fa": empty_i,
            "shared_fb": empty_i,
            "dihedral_deg": np.zeros(0, dtype=np.float64),
        }

    f = np.asarray(faces, dtype=np.int32)
    non_dup = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])
    f = f[non_dup]
    v64 = verts.astype(np.float64)
    cross = np.cross(v64[f[:, 1]] - v64[f[:, 0]], v64[f[:, 2]] - v64[f[:, 0]])
    cross_len = np.linalg.norm(cross, axis=1)
    areas = 0.5 * cross_len
    valid_f = areas >= 1e-12
    f = f[valid_f]
    areas = areas[valid_f]
    cross = cross[valid_f]
    cross_len = cross_len[valid_f]
    if len(f) == 0:
        return _extract_mesh_topology(verts, np.zeros((0, 3), dtype=np.int32))

    fn = (cross / np.maximum(cross_len[:, None], 1e-12)).astype(np.float32)

    e_pairs = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    e_faces = np.tile(np.arange(len(f), dtype=np.int32), 3)
    eu = np.minimum(e_pairs[:, 0], e_pairs[:, 1])
    ev = np.maximum(e_pairs[:, 0], e_pairs[:, 1])
    keys = eu.astype(np.int64) * (n_v + 1) + ev.astype(np.int64)

    order = np.argsort(keys, kind="mergesort")
    ks = keys[order]
    us = eu[order]
    vs = ev[order]
    fs = e_faces[order]

    is_new = np.empty(len(ks), dtype=bool)
    is_new[0] = True
    is_new[1:] = ks[1:] != ks[:-1]
    starts = np.flatnonzero(is_new)
    counts = np.diff(np.append(starts, len(ks)))

    b_idx = starts[counts == 1]
    s_idx = starts[counts >= 2]
    fa = fs[s_idx]
    fb = fs[s_idx + 1]
    if len(s_idx) > 0:
        dots = np.clip(np.sum(fn[fa].astype(np.float64) * fn[fb].astype(np.float64), axis=1), -1.0, 1.0)
        dihedral = np.degrees(np.arccos(dots))
    else:
        dihedral = np.zeros(0, dtype=np.float64)

    return {
        "faces": f,
        "face_normals": fn,
        "face_areas": areas,
        "unique_u": us[starts],
        "unique_v": vs[starts],
        "boundary_u": us[b_idx],
        "boundary_v": vs[b_idx],
        "shared_u": us[s_idx],
        "shared_v": vs[s_idx],
        "shared_fa": fa,
        "shared_fb": fb,
        "dihedral_deg": dihedral,
    }


def _neighbor_mean_positions(verts: np.ndarray, topo: Dict[str, Any]) -> Tuple[np.ndarray, np.ndarray]:
    """Computes 1-ring vertex neighbor mean positions and vertex degrees via unique edges."""
    n_v = len(verts)
    u, v = topo["unique_u"], topo["unique_v"]
    if len(u) == 0:
        return verts.astype(np.float64), np.zeros(n_v, dtype=np.int32)
    v64 = verts.astype(np.float64)
    nbr_sum = np.zeros((n_v, 3), dtype=np.float64)
    deg = np.zeros(n_v, dtype=np.int32)
    np.add.at(nbr_sum, u, v64[v])
    np.add.at(nbr_sum, v, v64[u])
    np.add.at(deg, u, 1)
    np.add.at(deg, v, 1)
    safe_deg = np.maximum(deg, 1)[:, None]
    avg = np.where(deg[:, None] > 0, nbr_sum / safe_deg, v64)
    return avg, deg


def clean_mesh_taubin_and_planar(
    verts: np.ndarray,
    faces: np.ndarray,
    taubin_iters: int = 2,
    planar_angle_deg: float = 4.0,
) -> Dict[str, Any]:
    """
    Vectorized port of OpenMVS Mesh::Clean + CPU --planar-vertex-ratio:
    removes degenerate triangles, applies shrinkage-free Taubin smoothing to non-crease interior
    vertices while preserving sharp creases (>= 28 deg), and quantifies planar decimation potential.
    """
    topo = _extract_mesh_topology(verts, faces)
    f_clean = topo["faces"]
    deg_removed = int(len(faces) - len(f_clean))
    n_v = len(verts)
    if n_v == 0 or len(f_clean) == 0:
        return {
            "vertices": verts.astype(np.float32),
            "faces": f_clean,
            "degenerate_removed": deg_removed,
            "crease_vertex_count": 0,
            "planar_vertex_count": 0,
            "planar_vertex_ratio": 0.0,
            "recommended_lod_reduction_pct": 0.0,
        }

    max_dih = np.zeros(n_v, dtype=np.float64)
    if len(topo["shared_u"]) > 0:
        np.maximum.at(max_dih, topo["shared_u"], topo["dihedral_deg"])
        np.maximum.at(max_dih, topo["shared_v"], topo["dihedral_deg"])

    boundary_mask = np.zeros(n_v, dtype=bool)
    if len(topo["boundary_u"]) > 0:
        boundary_mask[topo["boundary_u"]] = True
        boundary_mask[topo["boundary_v"]] = True

    crease_mask = max_dih >= 28.0
    v_cur = verts.astype(np.float64).copy()
    _, deg = _neighbor_mean_positions(v_cur, topo)
    free_mask = (~crease_mask) & (~boundary_mask) & (deg >= 2)

    if np.any(free_mask) and taubin_iters > 0:
        for _ in range(int(taubin_iters)):
            avg, _ = _neighbor_mean_positions(v_cur, topo)
            v_cur[free_mask] += 0.33 * (avg[free_mask] - v_cur[free_mask])
            avg2, _ = _neighbor_mean_positions(v_cur, topo)
            v_cur[free_mask] += -0.34 * (avg2[free_mask] - v_cur[free_mask])

    planar_mask = (~boundary_mask) & (deg >= 3) & (max_dih < float(planar_angle_deg))
    planar_cnt = int(planar_mask.sum())
    planar_ratio = float(planar_cnt / max(n_v, 1))
    return {
        "vertices": v_cur.astype(np.float32),
        "faces": f_clean,
        "degenerate_removed": deg_removed,
        "crease_vertex_count": int(crease_mask.sum()),
        "planar_vertex_count": planar_cnt,
        "planar_vertex_ratio": round(planar_ratio, 4),
        "recommended_lod_reduction_pct": round(min(75.0, planar_ratio * 85.0), 1),
    }


def _chain_edge_loops(edges: Sequence[Tuple[int, int]], verts: np.ndarray, max_loops: int = 4) -> List[Dict[str, Any]]:
    """Chains undirected edges into longest continuous polylines/loops for fastener instancing."""
    if not edges:
        return []
    adj: Dict[int, List[int]] = {}
    for a, b in edges:
        ia, ib = int(a), int(b)
        if ia == ib:
            continue
        adj.setdefault(ia, []).append(ib)
        adj.setdefault(ib, []).append(ia)

    visited_edges = set()
    chains: List[List[int]] = []

    def _edge_key(x: int, y: int) -> Tuple[int, int]:
        return (x, y) if x < y else (y, x)

    # Start from degree-1 nodes first, then closed cycles
    seeds = sorted(adj.keys(), key=lambda k: (len(adj[k]) != 1, k))
    for start in seeds:
        for nxt in adj[start]:
            ek = _edge_key(start, nxt)
            if ek in visited_edges:
                continue
            chain = [start, nxt]
            visited_edges.add(ek)
            cur = nxt
            prev = start
            while True:
                cands = [nb for nb in adj.get(cur, []) if nb != prev and _edge_key(cur, nb) not in visited_edges]
                if not cands:
                    break
                # Choose straightest continuation
                if len(cands) > 1:
                    d_in = verts[cur] - verts[prev]
                    d_in /= max(float(np.linalg.norm(d_in)), 1e-8)
                    best_nb = max(
                        cands,
                        key=lambda nb: float(np.dot(d_in, (verts[nb] - verts[cur]) / max(float(np.linalg.norm(verts[nb] - verts[cur])), 1e-8))),
                    )
                else:
                    best_nb = cands[0]
                visited_edges.add(_edge_key(cur, best_nb))
                chain.append(best_nb)
                prev, cur = cur, best_nb
                if cur == start or len(chain) >= 512:
                    break
            if len(chain) >= 4:
                chains.append(chain)

    chains.sort(key=len, reverse=True)
    loops_out: List[Dict[str, Any]] = []
    for ch in chains[:max_loops]:
        pts = verts[np.asarray(ch, dtype=np.int32)]
        segs = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        length_cm = float(segs.sum() * 100.0)
        if length_cm < 0.5:
            continue
        s_idx = np.linspace(0, len(pts) - 1, min(16, len(pts))).astype(np.int32)
        pts_s = pts[s_idx]
        pts_cm = [[round(float(p[0] * 100.0), 2), round(float(-p[2] * 100.0), 2), round(float(p[1] * 100.0), 2)] for p in pts_s]
        loops_out.append(
            {
                "vertex_count": len(ch),
                "closed": bool(ch[0] == ch[-1]),
                "loop_length_cm": round(length_cm, 2),
                "recommended_spacing_cm": round(max(0.8, min(4.0, length_cm / 12.0)), 2),
                "sample_pts_cm": pts_cm,
            }
        )
    return loops_out


def detect_sharp_edges_and_bevels(
    verts: np.ndarray,
    faces: np.ndarray,
    crease_angle_deg: float = 28.0,
) -> Dict[str, Any]:
    """
    Vectorized dihedral sharp-crease detector, physical bevel-strip width measurer,
    and seam loop extractor for Layer-2 bevel floor (>= 0.12 cm) and Layer-3 fasteners.
    """
    ext = (verts.max(axis=0) - verts.min(axis=0)) if len(verts) > 0 else np.zeros(3)
    min_dim_cm = float(min(ext[0], ext[1], ext[2]) * 100.0) if len(verts) > 0 else 1.0
    fallback_bevel_cm = max(0.15, min(1.5, min_dim_cm * 0.06))

    topo = _extract_mesh_topology(verts, faces)
    su, sv = topo["shared_u"], topo["shared_v"]
    dih = topo["dihedral_deg"]
    bu, bv = topo["boundary_u"], topo["boundary_v"]

    if len(su) == 0 and len(bu) == 0:
        return {
            "total_unique_edges": len(topo["unique_u"]),
            "sharp_crease_count": 0,
            "boundary_edge_count": 0,
            "sharp_edge_ratio": 0.0,
            "bevel_strip_count": 0,
            "measured_bevel_cm": None,
            "recommended_bevel_cm": round(max(0.12, fallback_bevel_cm), 3),
            "fastener_seam_loops": [],
        }

    sharp_mask = dih >= float(crease_angle_deg)
    sharp_cnt = int(sharp_mask.sum()) if len(dih) > 0 else 0

    measured_bevel_cm: Optional[float] = None
    bevel_strip_count = 0
    if len(su) > 0:
        elen = np.linalg.norm(verts[su].astype(np.float64) - verts[sv].astype(np.float64), axis=1)
        fa, fb = topo["shared_fa"], topo["shared_fb"]
        areas = topo["face_areas"]
        ha = 2.0 * areas[fa] / np.maximum(elen, 1e-6)
        hb = 2.0 * areas[fb] / np.maximum(elen, 1e-6)
        strip_w_cm = np.minimum(ha, hb) * 100.0
        bev_mask = (dih >= 8.0) & (dih < 55.0) & (strip_w_cm >= 0.10) & (strip_w_cm <= 2.5)
        bevel_strip_count = int(bev_mask.sum())
        if bevel_strip_count > 0:
            measured_bevel_cm = float(np.median(strip_w_cm[bev_mask]))

    seam_edges: List[Tuple[int, int]] = []
    if len(bu) > 0:
        seam_edges.extend(zip(bu.tolist(), bv.tolist()))
    if sharp_cnt > 0:
        seam_edges.extend(zip(su[sharp_mask].tolist(), sv[sharp_mask].tolist()))
    seam_loops = _chain_edge_loops(seam_edges[:4000], verts, max_loops=4)

    rec_bevel = max(0.12, measured_bevel_cm if measured_bevel_cm is not None else fallback_bevel_cm)
    return {
        "total_unique_edges": int(len(topo["unique_u"])),
        "sharp_crease_count": sharp_cnt,
        "boundary_edge_count": int(len(bu)),
        "sharp_edge_ratio": round(float(sharp_cnt / max(len(topo["unique_u"]), 1)), 4),
        "bevel_strip_count": bevel_strip_count,
        "measured_bevel_cm": round(measured_bevel_cm, 3) if measured_bevel_cm is not None else None,
        "recommended_bevel_cm": round(float(rec_bevel), 3),
        "fastener_seam_loops": seam_loops,
    }


def compute_curvature_wear_map(
    verts: np.ndarray,
    faces: np.ndarray,
    normals: np.ndarray,
) -> Dict[str, Any]:
    """
    Computes scale-normalized discrete Mean Curvature H = -dot(L(v), n) to drive the
    4-Channel Physical Wear Tensor (ConvexEdgeWear, CreviceGrime, SlopeDustMoss, TouchPolish).
    """
    n_v = len(verts)
    if n_v < 4:
        return {
            "convex_edge_wear": {"mean": 0.0, "p90": 0.0, "weight": 0.35},
            "cavity_crevice_grime": {"mean": 0.0, "p90": 0.0, "weight": 0.35},
            "gravity_slope_moss_dust": {"up_fraction": 0.33, "weight": 0.25},
            "grip_anchors_cm": [],
        }

    v64 = verts.astype(np.float64)
    n64 = normals.astype(np.float64)
    n64 /= np.maximum(np.linalg.norm(n64, axis=1, keepdims=True), 1e-8)

    if len(faces) > 0:
        topo = _extract_mesh_topology(verts, faces)
        avg_nbr, _ = _neighbor_mean_positions(v64, topo)
        u, v = topo["unique_u"], topo["unique_v"]
        mean_elen = float(np.mean(np.linalg.norm(v64[u] - v64[v], axis=1))) if len(u) > 0 else 0.01
    else:
        k_nn = min(9, n_v)
        tree = cKDTree(v64)
        dists, idxs = tree.query(v64, k=k_nn)
        avg_nbr = v64[idxs[:, 1:]].mean(axis=1)
        mean_elen = float(np.mean(dists[:, 1:]))

    lap = avg_nbr - v64
    h_signed = -np.sum(lap * n64, axis=1) / max(mean_elen, 1e-5)

    h_pos = np.maximum(h_signed, 0.0)
    h_neg = np.maximum(-h_signed, 0.0)
    conv_mean = float(h_pos.mean())
    conv_p90 = float(np.percentile(h_pos, 90.0))
    cav_mean = float(h_neg.mean())
    cav_p90 = float(np.percentile(h_neg, 90.0))

    up_frac = float(np.mean(n64[:, 1] > 0.55))
    ext = v64.max(axis=0) - v64.min(axis=0)
    y_min, y_span = float(v64[:, 1].min()), max(float(ext[1]), 1e-4)
    # Ergonomic grip anchors: upper-half or outer-rim moderate-curvature points
    upper_mask = v64[:, 1] >= (y_min + 0.45 * y_span)
    cand_pts = v64[upper_mask] if int(upper_mask.sum()) >= 3 else v64
    grip_anchors: List[List[float]] = []
    # Pick centroid of upper region + extreme X endpoints if wide
    top_c = cand_pts.mean(axis=0)
    grip_anchors.append([round(float(top_c[0] * 100.0), 2), round(float(-top_c[2] * 100.0), 2), round(float(top_c[1] * 100.0), 2)])
    if float(ext[0]) > 0.05:
        for side in (np.argmin(cand_pts[:, 0]), np.argmax(cand_pts[:, 0])):
            p = cand_pts[side]
            grip_anchors.append([round(float(p[0] * 100.0), 2), round(float(-p[2] * 100.0), 2), round(float(p[1] * 100.0), 2)])

    return {
        "convex_edge_wear": {
            "mean": round(conv_mean, 4),
            "p90": round(conv_p90, 4),
            "weight": round(float(np.clip(0.20 + 0.55 * conv_p90, 0.15, 0.85)), 3),
        },
        "cavity_crevice_grime": {
            "mean": round(cav_mean, 4),
            "p90": round(cav_p90, 4),
            "weight": round(float(np.clip(0.20 + 0.55 * cav_p90, 0.15, 0.85)), 3),
        },
        "gravity_slope_moss_dust": {
            "up_fraction": round(up_frac, 4),
            "weight": round(float(np.clip(0.15 + 0.60 * up_frac, 0.10, 0.80)), 3),
        },
        "grip_anchors_cm": grip_anchors[:3],
    }


def _parallel_transport_frames(
    pts: np.ndarray,
    closed: bool = False,
    hint_normal: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Computes Bishop / Parallel-Transport Frames (T, N, B) along a 3D polyline
    without Frenet-Serret inflection flips.
    """
    n = len(pts)
    T = np.zeros((n, 3), dtype=np.float64)
    N = np.zeros((n, 3), dtype=np.float64)
    B = np.zeros((n, 3), dtype=np.float64)
    for i in range(n):
        if closed:
            d = pts[(i + 1) % n] - pts[(i - 1) % n]
        elif i == 0:
            d = pts[1] - pts[0]
        elif i == n - 1:
            d = pts[-1] - pts[-2]
        else:
            d = pts[i + 1] - pts[i - 1]
        ln = float(np.linalg.norm(d))
        T[i] = d / ln if ln > 1e-8 else np.array([0.0, 1.0, 0.0], dtype=np.float64)

    ref = np.asarray(hint_normal, dtype=np.float64) if hint_normal is not None else np.array([0.0, 1.0, 0.0], dtype=np.float64)
    if abs(float(np.dot(T[0], ref))) > 0.90:
        ref = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        if abs(float(np.dot(T[0], ref))) > 0.90:
            ref = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    n0 = ref - float(np.dot(ref, T[0])) * T[0]
    N[0] = n0 / max(float(np.linalg.norm(n0)), 1e-8)
    B[0] = np.cross(T[0], N[0])

    for i in range(1, n):
        ax = np.cross(T[i - 1], T[i])
        ax_len = float(np.linalg.norm(ax))
        ni = N[i - 1].copy()
        if ax_len > 1e-6:
            ax /= ax_len
            ang = math.acos(float(np.clip(np.dot(T[i - 1], T[i]), -1.0, 1.0)))
            ca, sa = math.cos(ang), math.sin(ang)
            ni = ni * ca + np.cross(ax, ni) * sa + ax * float(np.dot(ax, ni)) * (1.0 - ca)
        ni -= float(np.dot(ni, T[i])) * T[i]
        N[i] = ni / max(float(np.linalg.norm(ni)), 1e-8)
        B[i] = np.cross(T[i], N[i])
    return T, N, B


def _resample_polyline(pts: np.ndarray, n_samples: int, closed: bool) -> np.ndarray:
    """Arc-length resamples a polyline into n_samples evenly spaced points."""
    if len(pts) <= 2:
        return pts
    work = np.vstack([pts, pts[0:1]]) if closed else pts
    diffs = np.linalg.norm(np.diff(work, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(diffs)])
    total = float(cum[-1])
    if total < 1e-6:
        return pts[:n_samples]
    ts = np.linspace(0.0, total, n_samples, endpoint=(not closed))
    out = np.column_stack([np.interp(ts, cum, work[:, d]) for d in range(3)])
    return out


def extract_spline_skeleton_sweep(
    verts: np.ndarray,
    faces: np.ndarray,
    n_samples: int = 10,
    max_components: int = 24,
) -> List[Dict[str, Any]]:
    """
    Extracts Parallel-Transport (Bishop frame) spline sweeps across connected mesh components
    using Farthest-Point Sampling + Voronoi medial contraction + MST-with-cycle-closure.
    Replaces coarse 8x8x8 AABB grids for curved, thin, hollow, or branched hero props.
    """
    n_v = len(verts)
    if n_v < 8:
        return []

    v64 = verts.astype(np.float64)
    if len(faces) > 0:
        edges = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
        rows = np.concatenate([edges[:, 0], edges[:, 1]])
        cols = np.concatenate([edges[:, 1], edges[:, 0]])
        adj = csr_matrix((np.ones(len(rows), dtype=np.float32), (rows, cols)), shape=(n_v, n_v))
        n_comp, labels = connected_components(adj, directed=False)
    else:
        n_comp = 1
        labels = np.zeros(n_v, dtype=np.int32)

    comp_sizes = np.bincount(labels)
    comp_ids = [int(cid) for cid in np.argsort(-comp_sizes) if comp_sizes[cid] >= 8][:max_components]

    sweeps: List[Dict[str, Any]] = []
    branch_counter = 0

    for cid in comp_ids:
        pts = v64[labels == cid]
        ext = pts.max(axis=0) - pts.min(axis=0)
        diag = float(np.linalg.norm(ext))
        if diag < 1e-4:
            continue

        centroid = pts.mean(axis=0)
        centered = pts - centroid[None, :]
        cov = (centered.T @ centered) / max(len(pts), 1)
        evals, evecs = np.linalg.eigh(cov)
        thin_normal = evecs[:, 0]
        major_axis = evecs[:, 2]
        minor_inplane = evecs[:, 1]
        if float(np.dot(np.cross(major_axis, thin_normal), minor_inplane)) < 0:
            minor_inplane = -minor_inplane

        # Handle filled 2D planar disks/plates (e.g. lenses, flat panels) as chord-varying ribbon sweeps
        is_flat_plate = (evals[0] / max(float(evals[1]), 1e-10)) < 0.08 and (evals[1] / max(float(evals[2]), 1e-10)) > 0.30
        if is_flat_plate:
            d_inplane = np.hypot(centered @ major_axis, centered @ minor_inplane)
            min_center_dist = float(d_inplane.min())
            if min_center_dist < 0.25 * math.sqrt(max(float(evals[2]), 1e-10)):
                proj_maj = centered @ major_axis
                p0, p1 = float(proj_maj.min()), float(proj_maj.max())
                n_ctrl = max(6, min(n_samples, 10))
                ts = np.linspace(p0 + 0.06 * (p1 - p0), p1 - 0.06 * (p1 - p0), n_ctrl)
                c_pts = np.array([centroid + t * major_axis for t in ts], dtype=np.float64)
                N = np.tile(thin_normal[None, :], (n_ctrl, 1))
                B = np.tile(minor_inplane[None, :], (n_ctrl, 1))
                radii_m: List[List[float]] = []
                half_step = 0.55 * (p1 - p0) / max(n_ctrl - 1, 1)
                for k, t_val in enumerate(ts):
                    m = np.abs(proj_maj - t_val) <= half_step * 1.4
                    sub_p = centered[m] if int(m.sum()) >= 3 else centered
                    pn = sub_p @ N[k]
                    pb = sub_p @ B[k]
                    n_mid = 0.5 * (float(pn.min()) + float(pn.max()))
                    b_mid = 0.5 * (float(pb.min()) + float(pb.max()))
                    c_pts[k] = centroid + t_val * major_axis + n_mid * N[k] + b_mid * B[k]
                    rx = max(0.0012, 0.5 * (float(pn.max()) - float(pn.min())))
                    rz = max(0.0012, 0.5 * (float(pb.max()) - float(pb.min())))
                    radii_m.append([round(rx, 5), round(rz, 5)])
                arc_cm = float(np.linalg.norm(c_pts[-1] - c_pts[0]) * 100.0)
                mean_r_cm = float(np.mean([0.5 * (r[0] + r[1]) for r in radii_m]) * 100.0)
                branch_counter += 1
                sweeps.append(
                    {
                        "branch_id": f"sweep_{branch_counter:02d}",
                        "component_id": int(cid),
                        "closed_loop": False,
                        "point_count": int(len(pts)),
                        "arc_length_cm": round(arc_cm, 2),
                        "mean_radius_cm": round(mean_r_cm, 3),
                        "curve_pts_m": [[round(float(x), 5) for x in p] for p in c_pts],
                        "curve_pts_cm_zup": [
                            [round(float(p[0] * 100.0), 2), round(float(-p[2] * 100.0), 2), round(float(p[1] * 100.0), 2)]
                            for p in c_pts
                        ],
                        "radii_m": radii_m,
                        "bishop_normals": [[round(float(x), 5) for x in nv] for nv in N],
                        "bishop_binormals": [[round(float(x), 5) for x in bv] for bv in B],
                    }
                )
                continue

        # Deterministic Farthest-Point Sampling (FPS)
        k_seeds = int(np.clip(round(diag / max(0.06 * diag, 0.004)), 8, 26))
        k_seeds = min(k_seeds, max(3, len(pts) // 3))
        first = int(np.argmax(np.linalg.norm(pts - centroid[None, :], axis=1)))
        seeds_idx = [first]
        min_d2 = np.sum((pts - pts[first][None, :]) ** 2, axis=1)
        for _ in range(1, k_seeds):
            nxt = int(np.argmax(min_d2))
            if min_d2[nxt] < 1e-10:
                break
            seeds_idx.append(nxt)
            d2 = np.sum((pts - pts[nxt][None, :]) ** 2, axis=1)
            min_d2 = np.minimum(min_d2, d2)

        centers = pts[np.asarray(seeds_idx, dtype=np.int32)].copy()
        if len(centers) < 3:
            continue

        # 2 iterations of Voronoi medial-axis contraction
        for _ in range(2):
            _, assign = cKDTree(centers).query(pts)
            new_c = []
            for k in range(len(centers)):
                m = assign == k
                if np.any(m):
                    new_c.append(pts[m].mean(axis=0))
            if len(new_c) < 3:
                break
            centers = np.asarray(new_c, dtype=np.float64)

        k_nodes = len(centers)
        if k_nodes < 3:
            continue

        # Euclidean MST + cycle closure for closed loops (e.g. eyeglass rims / rings)
        diff_mat = centers[:, None, :] - centers[None, :, :]
        dist_mat = np.linalg.norm(diff_mat, axis=-1)
        mst_csr = minimum_spanning_tree(dist_mat)
        coo = mst_csr.tocoo()
        graph_adj: List[set] = [set() for _ in range(k_nodes)]
        mst_lens: List[float] = []
        for u, v, w in zip(coo.row.tolist(), coo.col.tolist(), coo.data.tolist()):
            graph_adj[u].add(v)
            graph_adj[v].add(u)
            mst_lens.append(float(w))

        med_edge = float(np.median(mst_lens)) if mst_lens else diag * 0.1
        # Check if endpoints of a long tree chain lie close in 3D -> restore cycle edge
        leaves = [idx for idx in range(k_nodes) if len(graph_adj[idx]) == 1]
        if len(leaves) >= 2:
            best_pair: Optional[Tuple[int, int, float]] = None
            for i_a in range(len(leaves)):
                for i_b in range(i_a + 1, len(leaves)):
                    ua, ub = leaves[i_a], leaves[i_b]
                    d_ab = float(dist_mat[ua, ub])
                    if d_ab <= 2.4 * med_edge:
                        # BFS hop distance in MST
                        q = [(ua, 0)]
                        seen = {ua}
                        hops = 0
                        while q:
                            cur, dp = q.pop(0)
                            if cur == ub:
                                hops = dp
                                break
                            for nb in graph_adj[cur]:
                                if nb not in seen:
                                    seen.add(nb)
                                    q.append((nb, dp + 1))
                        if hops >= max(5, k_nodes // 2):
                            if best_pair is None or d_ab < best_pair[2]:
                                best_pair = (ua, ub, d_ab)
            if best_pair is not None:
                graph_adj[best_pair[0]].add(best_pair[1])
                graph_adj[best_pair[1]].add(best_pair[0])

        # Decompose graph into clean branch polylines
        visited_e = set()
        branches_nodes: List[Tuple[List[int], bool]] = []

        def _ek(a: int, b: int) -> Tuple[int, int]:
            return (a, b) if a < b else (b, a)

        # Open branches starting at degree != 2
        non2 = [i for i in range(k_nodes) if len(graph_adj[i]) != 2]
        for s_node in non2:
            for nb in sorted(graph_adj[s_node]):
                if _ek(s_node, nb) in visited_e:
                    continue
                path = [s_node, nb]
                visited_e.add(_ek(s_node, nb))
                prev, cur = s_node, nb
                while len(graph_adj[cur]) == 2:
                    nxts = [x for x in graph_adj[cur] if x != prev and _ek(cur, x) not in visited_e]
                    if not nxts:
                        break
                    nxt = nxts[0]
                    visited_e.add(_ek(cur, nxt))
                    path.append(nxt)
                    prev, cur = cur, nxt
                branches_nodes.append((path, False))

        # Pure closed cycles (all remaining unvisited edges have degree 2)
        for s_node in range(k_nodes):
            for nb in sorted(graph_adj[s_node]):
                if _ek(s_node, nb) in visited_e:
                    continue
                path = [s_node, nb]
                visited_e.add(_ek(s_node, nb))
                prev, cur = s_node, nb
                while True:
                    nxts = [x for x in graph_adj[cur] if x != prev and _ek(cur, x) not in visited_e]
                    if not nxts:
                        break
                    nxt = nxts[0]
                    visited_e.add(_ek(cur, nxt))
                    if nxt == s_node:
                        break
                    path.append(nxt)
                    prev, cur = cur, nxt
                branches_nodes.append((path, len(path) >= 4))

        # Filter tiny 2-node spurs if a main branch exists
        if len(branches_nodes) > 1:
            long_br = [b for b in branches_nodes if len(b[0]) >= 3]
            if long_br:
                branches_nodes = long_br

        for node_seq, is_closed in branches_nodes:
            if len(node_seq) < 2:
                continue
            raw_pts = centers[np.asarray(node_seq, dtype=np.int32)]
            target_n = max(14, n_samples) if is_closed else n_samples
            n_ctrl = min(max(4, target_n), max(4, len(raw_pts) * 2)) if len(raw_pts) < target_n else target_n
            c_pts = _resample_polyline(raw_pts, n_ctrl, closed=is_closed)
            if len(c_pts) < 3:
                continue

            T, N, B = _parallel_transport_frames(c_pts, closed=is_closed, hint_normal=thin_normal)
            _, pt_to_ctrl = cKDTree(c_pts).query(pts)
            radii_m: List[List[float]] = []
            for k in range(len(c_pts)):
                m = pt_to_ctrl == k
                if int(m.sum()) >= 3:
                    dp = pts[m] - c_pts[k][None, :]
                    pn = dp @ N[k]
                    pb = dp @ B[k]
                    n_lo, n_hi = float(np.percentile(pn, 10.0)), float(np.percentile(pn, 90.0))
                    b_lo, b_hi = float(np.percentile(pb, 10.0)), float(np.percentile(pb, 90.0))
                    c_pts[k] = c_pts[k] + 0.5 * (n_lo + n_hi) * N[k] + 0.5 * (b_lo + b_hi) * B[k]
                    rx = 0.5 * (n_hi - n_lo)
                    rz = 0.5 * (b_hi - b_lo)
                else:
                    rx = float(max(0.0015, 0.04 * diag))
                    rz = rx
                radii_m.append([round(max(0.0012, rx), 5), round(max(0.0012, rz), 5)])

            seg_lens = np.linalg.norm(np.diff(np.vstack([c_pts, c_pts[0:1]]) if is_closed else c_pts, axis=0), axis=1)
            arc_cm = float(seg_lens.sum() * 100.0)
            mean_r_cm = float(np.mean([0.5 * (r[0] + r[1]) for r in radii_m]) * 100.0)
            branch_counter += 1
            sweeps.append(
                {
                    "branch_id": f"sweep_{branch_counter:02d}",
                    "component_id": int(cid),
                    "closed_loop": bool(is_closed),
                    "point_count": int(len(pts)),
                    "arc_length_cm": round(arc_cm, 2),
                    "mean_radius_cm": round(mean_r_cm, 3),
                    "curve_pts_m": [[round(float(x), 5) for x in p] for p in c_pts],
                    "curve_pts_cm_zup": [
                        [round(float(p[0] * 100.0), 2), round(float(-p[2] * 100.0), 2), round(float(p[1] * 100.0), 2)]
                        for p in c_pts
                    ],
                    "radii_m": radii_m,
                    "bishop_normals": [[round(float(x), 5) for x in nv] for nv in N],
                    "bishop_binormals": [[round(float(x), 5) for x in bv] for bv in B],
                }
            )

    sweeps.sort(key=lambda s: s["arc_length_cm"], reverse=True)
    return sweeps


def _classify_primitive(
    verts: np.ndarray,
    norms: np.ndarray,
    slices: List[Dict[str, Any]],
    rep_info: Dict[str, Any],
    spline_sweeps: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[str, Dict[str, Any]]:
    ext = verts.max(axis=0) - verts.min(axis=0)
    dims_sorted = np.sort(ext)
    max_d, mid_d, min_d = float(dims_sorted[2]), float(dims_sorted[1]), float(dims_sorted[0])
    aspect = max_d / max(mid_d, 1e-4)
    diag = max(float(np.linalg.norm(ext)), 1e-4)

    # 1. Planar axis-aligned fraction (boxy / architectural / hard-surface)
    abs_n = np.abs(norms)
    axis_align_frac = float(np.mean(abs_n.max(axis=1) > 0.88))

    # 2. Voxel fill ratio (12x12x12) to detect hollow/thin branched structures
    span = np.maximum(ext, 1e-4)
    v_idx = np.clip(((verts - verts.min(axis=0)[None, :]) / span[None, :] * 11.0).astype(np.int32), 0, 11)
    occ_grid = np.zeros((12, 12, 12), dtype=bool)
    occ_grid[v_idx[:, 0], v_idx[:, 1], v_idx[:, 2]] = True
    voxel_fill_ratio = float(occ_grid.mean())

    # 3. Rotational circularity across slices
    circs = [s["circularity"] for s in slices]
    mean_circ = float(np.mean(circs))
    radii = [0.5 * (s["rx_m"] + s["rz_m"]) for s in slices]
    radial_cv = float(np.std(radii) / max(float(np.mean(radii)), 1e-4))

    # 4. Extract 8-point centerline spline for tube/sweep
    spine_pts = []
    for k in range(8):
        s_idx = min(len(slices) - 1, int(round(k * (len(slices) - 1) / 7.0)))
        sl = slices[s_idx]
        spine_pts.append([sl["cx_m"], sl["y_m"], sl["cz_m"]])

    # Prefer sweep when hollow/thin/branched spline skeleton fits cleanly
    if spline_sweeps and (voxel_fill_ratio < 0.35 or aspect >= 2.2 or len(spline_sweeps) >= 2):
        ctrl_all = np.vstack([np.asarray(sw["curve_pts_m"], dtype=np.float64) for sw in spline_sweeps])
        d_cov, _ = cKDTree(ctrl_all).query(verts.astype(np.float64))
        med_cov = float(np.median(d_cov))
        if med_cov < 0.08 * diag:
            return "sweep", {
                "branch_count": len(spline_sweeps),
                "voxel_fill_ratio": round(voxel_fill_ratio, 4),
                "median_spline_dist_cm": round(med_cov * 100.0, 3),
                "axis_align_frac": round(axis_align_frac, 4),
            }

    if mean_circ >= 0.80 and radial_cv < 0.45 and axis_align_frac < 0.72:
        return "meshLathe", {
            "mean_circularity": round(mean_circ, 4),
            "axis_align_frac": round(axis_align_frac, 4),
            "radial_cv": round(radial_cv, 4),
        }
    if axis_align_frac >= 0.65:
        return "bevelBox", {
            "axis_align_frac": round(axis_align_frac, 4),
            "mean_circularity": round(mean_circ, 4),
            "repeating_groups": rep_info["repeating_groups"],
        }
    if aspect >= 2.6:
        return "tube", {
            "aspect_ratio": round(aspect, 3),
            "mean_radius_m": round(float(np.mean([min(s["rx_m"], s["rz_m"]) for s in slices])), 5),
            "spine_pts_m": spine_pts,
        }
    return "surfaceNets", {
        "mean_circularity": round(mean_circ, 4),
        "axis_align_frac": round(axis_align_frac, 4),
        "aspect_ratio": round(aspect, 3),
        "spine_pts_m": spine_pts,
    }


def dissect_mesh_geometry(
    submeshes: List[SubMesh],
    input_up: str = "Y",
    unit_scale_to_m: float = 1.0,
) -> Tuple[Dict[str, Any], List[SubMesh]]:
    """
    Normalizes submeshes to WebGL2 (m, +Y up, bottom_center) and produces a full
    geometric & parametric blueprint covering Oriverse Weave (cm, +Z up) metrics.
    """
    if not submeshes:
        raise ValueError("No submeshes to dissect")

    normed_subs: List[SubMesh] = []
    all_v_list = []
    for sm in submeshes:
        v = sm.vertices.astype(np.float64) * float(unit_scale_to_m)
        n = sm.normals.astype(np.float64)
        if input_up.upper() == "Z":
            # (x_cm*scale, z_cm*scale, -y_cm*scale)
            v = np.stack([v[:, 0], v[:, 2], -v[:, 1]], axis=-1)
            n = np.stack([n[:, 0], n[:, 2], -n[:, 1]], axis=-1)
        all_v_list.append(v)
        normed_subs.append(
            SubMesh(sm.name, sm.material_name, sm.base_color_rgba, v.astype(np.float32), sm.indices, n.astype(np.float32), sm.joint_names)
        )

    all_v = np.vstack(all_v_list)
    vmin = all_v.min(axis=0)
    vmax = all_v.max(axis=0)
    cx = 0.5 * (vmin[0] + vmax[0])
    cz = 0.5 * (vmin[2] + vmax[2])
    y_ground = vmin[1]
    shift = np.array([-cx, -y_ground, -cz], dtype=np.float32)

    for sm in normed_subs:
        sm.vertices = (sm.vertices + shift[None, :]).astype(np.float32)

    all_shifted = np.vstack([sm.vertices for sm in normed_subs])
    g_min = all_shifted.min(axis=0)
    g_max = all_shifted.max(axis=0)
    g_ext_m = g_max - g_min
    g_com = all_shifted.mean(axis=0)

    # Support footprint margin in cm (bottom 8% vertices)
    bot_thresh = g_min[1] + 0.08 * max(float(g_ext_m[1]), 1e-4)
    bot_pts = all_shifted[all_shifted[:, 1] <= bot_thresh]
    if len(bot_pts) >= 3:
        bx0, bx1 = float(bot_pts[:, 0].min()), float(bot_pts[:, 0].max())
        bz0, bz1 = float(bot_pts[:, 2].min()), float(bot_pts[:, 2].max())
        margin_m = min(g_com[0] - bx0, bx1 - g_com[0], g_com[2] - bz0, bz1 - g_com[2])
    else:
        margin_m = 0.03
    com_margin_cm = max(1.5, float(margin_m) * 100.0) if margin_m > 0 else float(margin_m) * 100.0

    # Bilateral X-symmetry score via subsample KDTree
    samp_n = min(3000, len(all_shifted))
    idx_s = np.linspace(0, len(all_shifted) - 1, samp_n).astype(np.int32)
    pts_s = all_shifted[idx_s]
    pts_mir = pts_s.copy()
    pts_mir[:, 0] *= -1.0
    tree = cKDTree(pts_s)
    d_sym, _ = tree.query(pts_mir)
    diag_m = max(float(np.linalg.norm(g_ext_m)), 1e-4)
    sym_score = float(np.clip(1.0 - float(d_sym.mean()) / (0.12 * diag_m), 0.0, 1.0))

    sub_reports: List[Dict[str, Any]] = []
    all_joints: List[str] = []
    for sm in normed_subs:
        if sm.joint_names:
            all_joints = sm.joint_names
        clean_info = clean_mesh_taubin_and_planar(sm.vertices, sm.indices, taubin_iters=1)
        v = clean_info["vertices"] if len(clean_info["faces"]) > 0 else sm.vertices
        f = clean_info["faces"] if len(clean_info["faces"]) > 0 else sm.indices
        sm.vertices = v
        sm.indices = f
        if len(f) > 0:
            sm.normals = _compute_vertex_normals(v, f)

        smin_v = v.min(axis=0)
        smax_v = v.max(axis=0)
        sext_m = smax_v - smin_v
        lod_info = screen_space_lod_segments(sext_m.tolist())
        slices = _analyze_submesh_slices(v, n_slices=16)
        rep_info = _detect_repeating_clusters(v, f)
        sharp_info = detect_sharp_edges_and_bevels(v, f)
        wear_info = compute_curvature_wear_map(v, f, sm.normals)
        spline_sweeps = extract_spline_skeleton_sweep(v, f, n_samples=lod_info["sweep_path_samples"])
        prim_type, prim_stats = _classify_primitive(v, sm.normals, slices, rep_info, spline_sweeps=spline_sweeps)

        # Recommend bevel >= 0.12 cm from measured edge bevels or fallback
        rec_bevel_cm = sharp_info["recommended_bevel_cm"]

        sub_reports.append(
            {
                "name": sm.name,
                "material_name": sm.material_name,
                "base_color_rgba": [round(float(c), 4) for c in sm.base_color_rgba],
                "vertex_count": int(len(v)),
                "triangle_count": int(len(f)),
                "generator": prim_type,
                "generator_stats": prim_stats,
                "repeating_info": rep_info,
                "min_bevel_cm": rec_bevel_cm,
                "lod_segments": lod_info,
                "sharp_edges": sharp_info,
                "wear_tensor_profile": wear_info,
                "planar_clean_stats": {
                    "degenerate_removed": clean_info["degenerate_removed"],
                    "crease_vertex_count": clean_info["crease_vertex_count"],
                    "planar_vertex_count": clean_info["planar_vertex_count"],
                    "planar_vertex_ratio": clean_info["planar_vertex_ratio"],
                    "recommended_lod_reduction_pct": clean_info["recommended_lod_reduction_pct"],
                },
                "spline_sweeps": spline_sweeps,
                "webgl2_m_yup": {
                    "min": [round(float(x), 5) for x in smin_v],
                    "max": [round(float(x), 5) for x in smax_v],
                    "size_m": [round(float(x), 5) for x in sext_m],
                    "center_m": [round(float(x), 5) for x in (0.5 * (smin_v + smax_v))],
                },
                "oriverse_weave_cm_zup": {
                    "width_x_cm": round(float(sext_m[0] * 100.0), 2),
                    "depth_y_cm": round(float(sext_m[2] * 100.0), 2),
                    "height_z_cm": round(float(sext_m[1] * 100.0), 2),
                    "center_cm": [
                        round(float(0.5 * (smin_v[0] + smax_v[0]) * 100.0), 2),
                        round(float(-0.5 * (smin_v[2] + smax_v[2]) * 100.0), 2),
                        round(float(0.5 * (smin_v[1] + smax_v[1]) * 100.0), 2),
                    ],
                },
                "slices_16": slices,
            }
        )

    blueprint = {
        "coordinate_bridge": {
            "webgl2": "m, +Y up, ground XZ, pivot bottom_center",
            "oriverse_weave": "cm, +Z up, ground XY, pivot bottom_center",
            "conversion": "x_gl = x_cm*0.01, y_gl = z_cm*0.01, z_gl = -y_cm*0.01",
        },
        "global_bounds": {
            "size_m": [round(float(x), 5) for x in g_ext_m],
            "size_cm_zup": [
                round(float(g_ext_m[0] * 100.0), 2),
                round(float(g_ext_m[2] * 100.0), 2),
                round(float(g_ext_m[1] * 100.0), 2),
            ],
            "diagonal_m": round(diag_m, 5),
            "com_m": [round(float(x), 5) for x in g_com],
            "com_support_margin_cm": round(com_margin_cm, 2),
            "bilateral_x_symmetry": round(sym_score, 4),
            "total_vertices": int(len(all_shifted)),
            "total_triangles": int(sum(len(sm.indices) for sm in normed_subs)),
            "source_joint_count": len(all_joints),
        },
        "submeshes": sub_reports,
    }
    return blueprint, normed_subs


def sample_mesh_surface_points(submeshes: Sequence[SubMesh], total_samples: int = 4000) -> np.ndarray:
    """
    Deterministic area-weighted surface point sampler (modeled after OpenMVS Mesh::SamplePoints)
    so sparse-vertex triangle interiors (e.g. lenses, flat panels) are fairly represented in 3D Chamfer & IoU.
    """
    all_v = np.vstack([sm.vertices for sm in submeshes if len(sm.vertices) > 0])
    if len(all_v) == 0:
        return np.zeros((0, 3), dtype=np.float32)

    tri_chunks: List[np.ndarray] = []
    area_chunks: List[np.ndarray] = []
    for sm in submeshes:
        if len(sm.vertices) == 0 or len(sm.indices) == 0:
            continue
        v = sm.vertices
        f = sm.indices
        v0, v1, v2 = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
        a = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
        valid = a > 1e-12
        if np.any(valid):
            tri_chunks.append(np.stack([v0[valid], v1[valid], v2[valid]], axis=1))
            area_chunks.append(a[valid])

    if not tri_chunks:
        return all_v.astype(np.float32)

    tris = np.vstack(tri_chunks)
    areas = np.concatenate(area_chunks)
    tot_a = float(areas.sum())
    if tot_a <= 1e-12:
        return all_v.astype(np.float32)

    probs = areas / tot_a
    rng = np.random.default_rng(42)
    n_s = max(500, int(total_samples))
    fi = rng.choice(len(tris), size=n_s, p=probs)
    r1 = np.sqrt(rng.random(n_s))[:, None]
    r2 = rng.random(n_s)[:, None]
    surf_pts = (1.0 - r1) * tris[fi, 0] + r1 * (1.0 - r2) * tris[fi, 1] + (r1 * r2) * tris[fi, 2]
    return np.vstack([all_v.astype(np.float32), surf_pts.astype(np.float32)])


def compute_3d_chamfer_and_iou(
    pts_src: np.ndarray,
    pts_recon: np.ndarray,
    voxel_res: int = 32,
) -> Dict[str, float]:
    """Computes bidirectional Chamfer distance (cm & % of diag) + 3D Voxel Occupancy IoU."""
    s = np.asarray(pts_src, dtype=np.float64)
    r = np.asarray(pts_recon, dtype=np.float64)
    if len(s) == 0 or len(r) == 0:
        return {"chamfer_cm": 999.0, "chamfer_pct_diag": 100.0, "voxel_iou": 0.0}

    # Cap sample points for speed
    if len(s) > 4000:
        s = s[np.linspace(0, len(s) - 1, 4000).astype(np.int32)]
    if len(r) > 4000:
        r = r[np.linspace(0, len(r) - 1, 4000).astype(np.int32)]

    ts = cKDTree(s)
    tr = cKDTree(r)
    d_sr, _ = tr.query(s)
    d_rs, _ = ts.query(r)
    chamfer_m = 0.5 * (float(d_sr.mean()) + float(d_rs.mean()))

    bmin = np.minimum(s.min(axis=0), r.min(axis=0))
    bmax = np.maximum(s.max(axis=0), r.max(axis=0))
    span = np.maximum(bmax - bmin, 1e-4)
    diag_m = max(float(np.linalg.norm(span)), 1e-4)

    # Pad cubic bounds slightly so thin shapes have robust voxelization
    pad = span * 0.04
    bmin -= pad
    bmax += pad
    span = bmax - bmin

    def _vox(pts: np.ndarray) -> np.ndarray:
        idx = np.clip(((pts - bmin[None, :]) / span[None, :] * (voxel_res - 1)).astype(np.int32), 0, voxel_res - 1)
        grid = np.zeros((voxel_res, voxel_res, voxel_res), dtype=bool)
        grid[idx[:, 0], idx[:, 1], idx[:, 2]] = True
        return grid

    vs = _vox(s)
    vr = _vox(r)
    inter = int(np.sum(vs & vr))
    union = int(np.sum(vs | vr))
    iou = float(inter / max(union, 1))
    return {
        "chamfer_cm": round(chamfer_m * 100.0, 3),
        "chamfer_pct_diag": round((chamfer_m / diag_m) * 100.0, 3),
        "voxel_iou": round(iou, 4),
    }


def _project_and_splat(
    pts: np.ndarray,
    norms: Optional[np.ndarray],
    view: str,
    size: int = 320,
    color: Tuple[int, int, int] = (56, 189, 248),
) -> np.ndarray:
    """Pure-NumPy orthographic Z-buffer point/surface rasterizer."""
    img = np.full((size, size, 3), 18, dtype=np.uint8)
    if len(pts) == 0:
        return img

    p = pts.copy()
    n = norms.copy() if norms is not None else np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float32), (len(p), 1))
    if view == "front":
        u, v, z = p[:, 0], p[:, 1], p[:, 2]
        light_dot = np.clip(0.35 + 0.65 * np.abs(n[:, 2]), 0.25, 1.0)
    elif view == "side":
        u, v, z = -p[:, 2], p[:, 1], p[:, 0]
        light_dot = np.clip(0.35 + 0.65 * np.abs(n[:, 0]), 0.25, 1.0)
    elif view == "top":
        u, v, z = p[:, 0], -p[:, 2], p[:, 1]
        light_dot = np.clip(0.35 + 0.65 * np.abs(n[:, 1]), 0.25, 1.0)
    else:
        # Isometric 35-deg view
        ca, sa = math.cos(0.65), math.sin(0.65)
        cb, sb = math.cos(0.45), math.sin(0.45)
        xr = p[:, 0] * ca - p[:, 2] * sa
        zr = p[:, 0] * sa + p[:, 2] * ca
        yr = p[:, 1] * cb - zr * sb
        zz = p[:, 1] * sb + zr * cb
        u, v, z = xr, yr, zz
        light_dot = np.clip(0.4 + 0.6 * np.abs(n[:, 1] * 0.6 + n[:, 2] * 0.5 + n[:, 0] * 0.4), 0.25, 1.0)

    umin, umax = float(u.min()), float(u.max())
    vmin, vmax = float(v.min()), float(v.max())
    span = max(umax - umin, vmax - vmin, 1e-4) * 1.18
    uc = 0.5 * (umin + umax)
    vc = 0.5 * (vmin + vmax)

    px = np.clip(((u - uc) / span + 0.5) * (size - 4) + 2, 0, size - 1).astype(np.int32)
    py = np.clip((0.5 - (v - vc) / span) * (size - 4) + 2, 0, size - 1).astype(np.int32)

    order = np.argsort(z)  # back-to-front painter order
    col_arr = np.asarray(color, dtype=np.float32)
    for idx in order:
        x0, y0 = int(px[idx]), int(py[idx])
        c = np.clip(col_arr * float(light_dot[idx]), 0, 255).astype(np.uint8)
        img[max(0, y0 - 1) : min(size, y0 + 2), max(0, x0 - 1) : min(size, x0 + 2)] = c
    return img


def render_ortho_blueprint_sheet(
    pts_src: np.ndarray,
    norms_src: Optional[np.ndarray],
    out_path: Path,
    pts_recon: Optional[np.ndarray] = None,
    title: str = "PROCEDURAL 3D BLUEPRINT",
) -> None:
    """Renders 4-View Orthographic Sheet (Front, Side, Top, Iso) with optional Procedural Recon overlay."""
    sz = 320
    pad = 10
    rows = 2 if pts_recon is not None else 1
    bw = sz * 4 + pad * 5
    bh = rows * (sz + 26) + 46
    sheet = Image.new("RGB", (bw, bh), (11, 15, 25))
    draw = ImageDraw.Draw(sheet)
    draw.text((12, 12), title, fill=(56, 189, 248))

    views = [("front", "FRONT (+Z)"), ("side", "SIDE (+X)"), ("top", "TOP (+Y)"), ("iso", "ISOMETRIC")]
    for c_idx, (vkey, vlbl) in enumerate(views):
        x0 = pad + c_idx * (sz + pad)
        y0 = 40
        draw.text((x0 + 4, y0), f"PROXY {vlbl}", fill=(226, 232, 240))
        arr = _project_and_splat(pts_src, norms_src, vkey, size=sz, color=(96, 165, 250))
        sheet.paste(Image.fromarray(arr), (x0, y0 + 18))

        if pts_recon is not None:
            y1 = y0 + sz + 26
            draw.text((x0 + 4, y1), f"PROCEDURAL {vlbl}", fill=(52, 211, 153))
            arr2 = _project_and_splat(pts_recon, None, vkey, size=sz, color=(52, 211, 153))
            sheet.paste(Image.fromarray(arr2), (x0, y1 + 18))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=92)
