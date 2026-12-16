"""Build the MOD3 index stream directly from evaluated Blender corners."""
import bpy
import numpy as np

from ..common.message_functions import addErrorToDict
from .mod3_parser import WriteToUVBuffer
from .blender_shape_keys import array
from .shape_normals import normal_mesh, read_corner_vectors


def sharp_groups(mesh, vertex_ids):
    """Label disconnected fans at sharp edges, including coplanar marked edges."""
    # use_edge_sharp also reads the legacy edge flag (Blender 3.x).
    cuts = array(mesh.edges, "use_edge_sharp", dtype=np.bool_).ravel()
    if not cuts.any():
        return None
    marked = set(array(mesh.edges, "vertices", 2)[cuts].ravel().tolist())
    parents = {}
    def find(i):
        while i in parents:
            i = parents[i]
        return i
    by_edge = {}
    edges = array(mesh.loops, "edge_index").ravel()
    for face in mesh.polygons:
        start, count = face.loop_start, face.loop_total
        for i in range(start, start + count):
            vert = int(vertex_ids[i])
            if vert not in marked:
                continue
            for edge in (edges[i], edges[i-1 if i > start else start+count-1]):
                if not cuts[edge]:
                    j = by_edge.setdefault((vert, edge), i)
                    a, b = find(i), find(j)
                    if a != b:
                        parents[a] = b
    return [find(i) if int(v) in marked else -1 for i, v in enumerate(vertex_ids)]


def checkObjForUVDoubling(obj):
    """Quick inspection for scripts. The writer groups UVs and other attributes together."""
    mesh = obj.data
    vertices = array(mesh.loops, "vertex_index").ravel()
    for uv in mesh.uv_layers:
        encoded = WriteToUVBuffer(array(uv.data, "uv", 2, np.float32), len(vertices))
        seen = {}
        for vertex, bits in zip(vertices, np.frombuffer(encoded, dtype="<u4")):
            if seen.setdefault(vertex, bits) != bits:
                return True
    return False


def tangent_frame(mesh, triangles, vertices, normals, uvs):
    # MikkTSpace in Blender 4.3 accepts triangles and quads only. For n-gons
    # use the *same* triangulation as the index buffer. Keep a mapping back to
    # original corners so custom normals, morph normals and UVs stay aligned.
    temp = None
    try:
        loops = np.arange(len(vertices), dtype=np.int32)
        target = mesh
        if uvs is not None:
            if np.any(array(mesh.polygons, "loop_total") > 4):
                temp = bpy.data.meshes.new(".mhw_tangents")
                target = temp
                loops = triangles.ravel()
                temp.from_pydata(array(mesh.vertices, "co", 3, np.float32).tolist(),
                                 [], vertices[triangles].tolist())
                temp.polygons.foreach_set("use_smooth", np.ones(len(triangles), dtype=np.bool_))
                temp.uv_layers.new().data.foreach_set("uv", uvs[loops].ravel())
                if hasattr(temp, "use_auto_smooth"):
                    temp.use_auto_smooth = True
                temp.normals_split_custom_set(normals[loops].tolist())
                temp.update()
                triangles = np.arange(len(loops), dtype=np.int32).reshape(-1, 3)
            target.calc_tangents(uvmap=target.uv_layers[0].name)
        tangents = array(target.loops, "tangent", 3, np.float32)
        sign = array(target.loops, "bitangent_sign", 1, np.float32)
        packed = np.floor(np.column_stack((tangents.astype(np.float64) * 1.001, sign)) * 127)
        return loops, triangles, packed.astype(np.int8)
    finally:
        if temp is not None:
            bpy.data.meshes.remove(temp)


def layout(mesh, uv_flags, has_color, options, shape_groups, errors, name):
    """An exported vertex always belongs to exactly one evaluated source vertex."""
    vertices = array(mesh.loops, "vertex_index").ravel()
    auto, sharp = options["autoSolveRepeatedUVs"], options["preserveSharpEdges"]
    groups = sharp_groups(mesh, vertices) if sharp else None
    uv_data, uv_bits = {}, []
    for index, used in enumerate(uv_flags):
        if not used:
            continue
        uv = array(mesh.uv_layers[index].data, "uv", 2, np.float32)
        with np.errstate(over="ignore", invalid="ignore"):
            raw = WriteToUVBuffer(uv, len(uv))
        if not np.isfinite(np.frombuffer(raw, dtype="<f2")).all():
            raise ValueError(f"{name}: invalid UV{index + 1} / UV 超出半精度范围")
        uv_data[f"UV{index+1}"] = uv
        uv_bits.append(np.frombuffer(raw, dtype="<u4"))
    with normal_mesh(mesh) as current:
        current.calc_loop_triangles()
        triangles = array(current.loop_triangles, "loops", 3)
        normals = read_corner_vectors(current)
        loops, triangles, packed_t = tangent_frame(current, triangles, vertices, normals, uv_data.get("UV1"))
    packed_n = np.floor(normals.astype(np.float64) * 127).astype(np.int8)
    colors = array(mesh.vertex_colors[0].data, "color", 4, np.float32) if has_color else None
    packed_c = (colors * 255).astype(np.uint8).view("<u4").ravel() if has_color else None
    # Keep the original index of each vertex's first corner. Append only new variants.
    sources = list(range(len(mesh.vertices)))
    first = [-1] * len(sources)
    first_tangent = first.copy()
    assigned = {}
    seen_uv = {}
    loop_map = np.empty(len(loops), dtype=np.int32)
    for j, i in enumerate(loops.tolist()):
        v = int(vertices[i])
        uv_key = tuple(int(bits[i]) for bits in uv_bits)
        if not auto and seen_uv.setdefault(v, uv_key) != uv_key:
            addErrorToDict(errors, "MultipleUVsAssignedToVertex", objectName=name)
        key = (v, uv_key, groups[i] if groups else None,
               packed_n[i].tobytes() if sharp else None,
               packed_t[j].tobytes() if sharp or auto else None,
               int(packed_c[i]) if has_color else None,
               int(shape_groups[i]) if shape_groups is not None else None)
        out = assigned.get(key)
        if out is None:
            if first[v] == -1:
                out = v
                first[v] = i
                first_tangent[v] = j
            else:
                out = len(first)
                sources.append(v)
                first.append(i)
                first_tangent.append(j)
            assigned[key] = out
        loop_map[j] = out
    if -1 in first:
        addErrorToDict(errors, "LooseVerticesOnSubMesh", objectName=name)
    return (np.asarray(sources, dtype=np.int32), np.asarray(first, dtype=np.int32),
            loop_map[triangles], {k: uv[first] for k, uv in uv_data.items()},
            normals[first], packed_t[first_tangent], colors[first] if has_color else [])
