"""Blender sampling and reconstruction for the embedded MOD3 shape key block."""
import bpy
import numpy as np

from .shape_codec import CURVES, ROW
from .shape_normals import NormalSampler, restore_normals, bind_normals


def array(items, prop, width=1, dtype=np.int32):
    result = np.empty((len(items), width), dtype=dtype)
    items.foreach_get(prop, result.ravel())
    return result


def topology(mesh, identity_name):
    identity = mesh.attributes.get(identity_name)
    if identity is None or identity.domain != "POINT" or identity.data_type != "INT":
        raise ValueError("Modifier stack discarded the source vertex IDs / 修改器丢失了顶点编号")
    return (array(identity.data, "value"), array(mesh.edges, "vertices", 2),
            array(mesh.loops, "vertex_index"), array(mesh.polygons, "loop_total"))


def mask_weights(mesh, group_ids):
    weights = {idx: np.zeros(len(mesh.vertices), dtype=np.float32) for idx in group_ids}
    if weights:
        for v in mesh.vertices:
            for g in v.groups:
                if g.group in weights:
                    weights[g.group][v.index] = g.weight
    return weights


def sample_shapes(obj, depsgraph, mode="AUTO", transform=None):
    """Evaluate authored coordinates on a private object, through its modifier stack."""
    shape_data = obj.data.shape_keys
    blocks = list(shape_data.key_blocks)
    names = {k.name: i for i, k in enumerate(blocks)}
    used_groups = list(dict.fromkeys(k.vertex_group for k in blocks
                                     if k.vertex_group and k.vertex_group in obj.vertex_groups))
    group_ids = [obj.vertex_groups[name].index for name in used_groups]
    sampler = NormalSampler(obj, mode, transform)
    source = obj.copy()
    raw = obj.data.copy()
    basis_mesh = None
    try:
        # On 3.x and 4.0 custom split normals are ignored until auto smooth
        # is enabled. Only change the private mesh used for export.
        if hasattr(raw, "use_auto_smooth") and raw.has_custom_normals:
            raw.use_auto_smooth = True
        source.data = raw
        source.shape_key_clear()
        bpy.context.scene.collection.objects.link(source)
        source.hide_viewport = False
        identity = raw.attributes.new("mhw_source_vertex", "INT", "POINT")
        identity_name = identity.name
        identity.data.foreach_set("value", np.arange(1, len(raw.vertices) + 1, dtype=np.int32))
        keys = []
        for index, block in enumerate(blocks):
            coords = array(block.data, "co", 3, np.float32)
            if not np.isfinite(coords).all():
                raise ValueError(f"{obj.name} / {block.name}: non-finite shape coordinates")
            raw.vertices.foreach_set("co", coords.ravel())
            raw.update()
            bpy.context.view_layer.update()
            evaluated = source.evaluated_get(depsgraph)
            current = evaluated.data
            current_topology = topology(current, identity_name)
            points = array(current.vertices, "co", 3, np.float32)
            if not np.isfinite(points).all():
                raise ValueError(f"{obj.name} / {block.name}: non-finite evaluated coordinates")
            if index == 0:
                basis_mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True,
                                                            depsgraph=depsgraph)
                base_points, base_topology = points, current_topology
                weights = mask_weights(basis_mesh, group_ids)
            elif not all(np.array_equal(a, b) for a, b in zip(base_topology, current_topology)):
                raise ValueError(f"{obj.name} / {block.name}: 顶点拓扑随形态键改变 / modifier topology changes with this key")
            if index == 0:
                delta = None
            else:
                delta = points - base_points
                changed = np.flatnonzero(np.any(delta != 0, axis=1))
                if len(changed) * ROW.itemsize < delta.nbytes:
                    sparse = np.empty(len(changed), dtype=ROW)
                    sparse["index"], sparse["delta"] = changed, delta[changed]
                    delta = sparse
            keys.append(dict(name=block.name, parent=names[block.relative_key.name],
                             mask=used_groups.index(block.vertex_group) if block.vertex_group in used_groups else -1,
                             frame=block.frame, min=block.slider_min, max=block.slider_max,
                             value=block.value, curve=CURVES.index(block.interpolation), mute=block.mute,
                             delta=delta))
            sampler.sample(current, points, coords, keys[-1], index)
        basis_mesh.attributes.remove(basis_mesh.attributes[identity_name])
        link = basis_mesh.attributes.new("mhw_evaluated_vertex", "INT", "POINT")
        link.data.foreach_set("value", np.arange(1, len(base_points) + 1, dtype=np.int32))
        result = dict(keys=keys, masks=[(name, weights[idx]) for name, idx in zip(used_groups, group_ids)],
                      time=shape_data.eval_time, relative=shape_data.use_relative,
                      mapping=link.name, basis_count=len(base_points))
        sampler.finish(result)
        return basis_mesh, result
    except Exception:
        if basis_mesh is not None:
            bpy.data.meshes.remove(basis_mesh)
        raise
    finally:
        sampler.close()
        bpy.data.objects.remove(source, do_unlink=True)
        bpy.data.meshes.remove(raw)


def bind_export_vertices(shapes, mesh, transform, sources=None, corners=None):
    """Map both compact and dense samples through the final corner layout."""
    link = mesh.attributes.get(shapes.pop("mapping"))
    if link is None:
        raise ValueError("Missing shape key vertex mapping after mesh split")
    ids = array(link.data, "value").ravel() - 1
    if len(ids) != len(mesh.vertices) or (ids < 0).any() or (ids >= shapes.pop("basis_count")).any():
        raise ValueError("Invalid shape key vertex mapping after mesh split")
    if sources is not None:
        ids = ids[sources]
    shapes["vertices"] = len(ids)
    direct = np.array_equal(ids, np.arange(len(ids)))
    if not direct:
        # One-to-many: enumerate each source vertex's output copies in O(rows + copies).
        order = np.argsort(ids, kind="stable")
        boundaries = np.r_[0, np.cumsum(np.bincount(ids, minlength=len(mesh.vertices)))]
    bind_normals(shapes, ids, corners)
    linear = np.asarray(transform.to_3x3(), dtype=np.float64)
    for key in shapes["keys"]:
        delta = key.pop("delta")
        if delta is None:
            key["rows"] = np.empty(0, dtype=ROW)
            continue
        if delta.dtype == ROW:
            changed, values = delta["index"], delta["delta"]
            if not direct and len(changed):
                counts = boundaries[changed+1] - boundaries[changed]
                offsets = np.repeat(boundaries[changed] - (counts.cumsum() - counts), counts)
                mapped = order[offsets + np.arange(len(offsets))]
                sort = np.argsort(mapped)
                changed = mapped[sort]
                values = np.repeat(values, counts, axis=0)[sort]
        else:
            values = delta[ids]
            changed = np.flatnonzero(np.any(values != 0, axis=1))
            values = values[changed]
        game_delta = (values @ linear.T).astype(np.float32)
        if not np.isfinite(game_delta).all():
            raise ValueError(f"{key['name']}: non-finite MOD3 shape key displacement")
        keep = np.any(game_delta != 0, axis=1)
        rows = np.empty(np.count_nonzero(keep), dtype=ROW)
        rows["index"], rows["delta"] = changed[keep], game_delta[keep]
        key["rows"] = rows
    shapes["masks"] = [(name, weights[ids]) for name, weights in shapes["masks"]]
    return shapes


def import_masks(obj, masks):
    result = []
    existing = {g.index for name, _ in masks if (g := obj.vertex_groups.get(name)) is not None}
    weights = mask_weights(obj.data, existing)
    for name, values in masks:
        group = obj.vertex_groups.get(name)
        # The native skin weights may have undergone MOD3 quantization. Keep those
        # intact if the authored mask requires different weights on the same bone.
        if group is None or not np.array_equal(weights.get(group.index), values):
            group = obj.vertex_groups.new(name=name if group is None else name + "_mask")
            for i in np.flatnonzero(values):
                group.add([int(i)], float(values[i]), "REPLACE")
        result.append(group.name)
    return result


def restore_shapes(obj, shapes, import_matrix):
    masks = import_masks(obj, shapes["masks"])
    base = array(obj.data.vertices, "co", 3, np.float32)
    linear = np.asarray(import_matrix.to_3x3(), dtype=np.float64)
    blocks = []
    temporary_basis = None
    if not shapes["relative"] and shapes["keys"][0]["frame"] != 0.0:
        temporary_basis = obj.shape_key_add(from_mix=False)
        temporary_basis.name = ".mhw_temporary_basis"
        obj.data.shape_keys.use_relative = False
    for i, key in enumerate(shapes["keys"]):
        if (i or temporary_basis is not None) and not shapes["relative"]:
            obj.data.shape_keys.eval_time = key["frame"]
        block = obj.shape_key_add(name=key["name"], from_mix=False)
        if i == 0:
            obj.data.shape_keys.use_relative = shapes["relative"]
            if temporary_basis is not None:
                obj.shape_key_remove(temporary_basis)
                block.name = key["name"]
                temporary_basis = None
        rows = key["rows"]
        if len(rows):
            coords = base.copy()
            coords[rows["index"]] += rows["delta"] @ linear.T
            block.data.foreach_set("co", coords.ravel())
        block.interpolation = CURVES[key["curve"]]
        # Expand first, so Blender's min/max setters cannot clamp either end.
        block.slider_min = min(0, key["min"])
        block.slider_max = key["max"]
        block.slider_min = key["min"]
        block.value, block.mute = key["value"], key["mute"]
        if key["mask"] >= 0:
            block.vertex_group = masks[key["mask"]]
        blocks.append(block)
    for block, key in zip(blocks, shapes["keys"]):
        block.relative_key = blocks[key["parent"]]
    obj.data.shape_keys.eval_time = shapes["time"]
    obj.active_shape_key_index = 0
    restore_normals(obj, shapes)
    obj.data.update()
