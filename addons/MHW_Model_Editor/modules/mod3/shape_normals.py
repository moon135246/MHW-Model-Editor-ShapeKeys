"""Optional MOD3 morph normals. Authoring is local, target bytes are in MOD3 space."""
import base64
from contextlib import contextmanager
import hashlib
import json

import bpy
import numpy as np

from .shape_codec import NORMAL_MODES, NORMAL_ROW, validate_normals

MODE = "MHW_NormalMode"
FLAGS = "MHW_StaticNormals"
CACHE = "MHW_ImportedNormals"


def static_names(data):
    return set(json.loads(data.get(FLAGS, "[]")))


def packed(a):
    length = np.linalg.norm(a, axis=1, keepdims=True)
    return np.rint(np.divide(a, length, out=np.zeros_like(a), where=length > 1e-10) * 127).astype(np.int8)


def vectors(items, prop, dtype=np.float32, width=3):
    a = np.empty((len(items), width), dtype)
    items.foreach_get(prop, a.ravel())
    return a


@contextmanager
def normal_mesh(mesh):
    # 3.1 can retain invalid polygon normals after transform() or foreach_set
    # even after calc_normals_split(). A copy rebuilds the geometry cache.
    if bpy.app.version[:2] != (3, 1):
        yield mesh
        return
    fresh = mesh.copy()
    try:
        yield fresh
    finally:
        bpy.data.meshes.remove(fresh)


def corner_vectors(mesh):
    with normal_mesh(mesh) as current:
        return read_corner_vectors(current)


def read_corner_vectors(mesh):
    # Through 4.0 split normals are a lazy loop cache. Some builds expose an
    # empty corner_normals collection even while the loop API is available.
    if hasattr(mesh, "calc_normals_split"):
        mesh.calc_normals_split()
        result = vectors(mesh.loops, "normal")
    else:
        result = vectors(mesh.corner_normals, "vector")
    if len(result) != len(mesh.loops) or not np.isfinite(result).all():
        raise ValueError(f"{mesh.name}: invalid split normals")
    return result


def fingerprint(points):
    return hashlib.blake2b(points.tobytes(), digest_size=16).hexdigest()


def base_signature(mesh, points, normals):
    return (fingerprint(points) + fingerprint(normals) +
            fingerprint(vectors(mesh.loops, "vertex_index", np.int32, 1)) +
            fingerprint(vectors(mesh.polygons, "loop_total", np.int32, 1)))


def restore_normals(obj, shapes):
    mode = shapes.get("normal_mode", 0)
    if not mode:
        return
    data = obj.data.shape_keys
    data[MODE] = NORMAL_MODES[mode]
    data[FLAGS] = json.dumps([k["name"] for k in shapes["keys"] if k.get("static")])
    mesh = obj.data
    mesh.update()
    basis = base_signature(mesh, vectors(mesh.vertices, "co"), corner_vectors(mesh))
    entries = {}
    for k, block in zip(shapes["keys"][1:], list(data.key_blocks)[1:]):
        if not k.get("static"):
            entries[k["name"]] = [fingerprint(vectors(block.data, "co")),
                                  base64.b64encode(k["normals"].tobytes()).decode("ascii")]
    data[CACHE] = json.dumps([basis, entries], separators=(",", ":"))


def rotate_normals(n, a, b):
    """Shortest rotation between geometric normals, retaining authored shading offsets."""
    axis = np.cross(a, b)
    dot = np.sum(a * b, axis=1, keepdims=True).clip(-1, 1)
    first = np.cross(axis, n)
    out = n + first + np.cross(axis, first) / np.maximum(1 + dot, 1e-6)
    back = dot[:, 0] < -.99999
    if back.any():
        # An antipodal pair has no unique rotation. Choose a perpendicular axis.
        v = a[back]
        u = np.cross(v, np.eye(3)[np.argmin(np.abs(v), axis=1)])
        u /= np.maximum(np.linalg.norm(u, axis=1, keepdims=True), 1e-10)
        out[back] = 2 * np.sum(u * n[back], axis=1, keepdims=True) * u - n[back]
    return out


def incident_areas(points, triangles):
    """Twice the total triangle area at each vertex, in object space."""
    a, b, c = points[triangles].transpose(1, 0, 2)
    areas = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    return np.bincount(triangles.ravel(), np.repeat(areas, 3), minlength=len(points))


class NormalSampler:
    def __init__(self, obj, mode, transform):
        self.temp = None
        self.cache = {}
        self.groups = None
        data = obj.data.shape_keys
        previous = data.get(MODE, "STATIC")
        self.mode = previous if mode == "AUTO" else mode
        if self.mode == "STATIC":
            return
        self.static = static_names(data)
        self.inverse = np.asarray(transform.to_3x3().inverted(), dtype=np.float64)
        self.saved = None
        if self.mode == previous and CACHE in data and np.allclose(obj.matrix_world.to_3x3(), np.eye(3), atol=1e-6):
            self.saved = json.loads(data[CACHE])
            self.original = obj.data

    def sample(self, mesh, points, authored, key, index):
        if self.mode == "STATIC":
            return
        if not index:
            self.base = corner_vectors(mesh)
            self.packed = packed(self.base @ self.inverse)
            self.groups = np.zeros(len(self.base), dtype=np.uint64)
            # Match the author's exact data before allowing small evaluation drift.
            # A rest-pose armature can perturb positions by one float32 step.
            if self.saved:
                original = corner_vectors(self.original)
                if (self.saved[0] == base_signature(self.original, authored, original)
                        and self.saved[0] == base_signature(mesh, authored, original)
                        and authored.shape == points.shape and original.shape == self.base.shape
                        and np.allclose(points, authored, atol=2e-6, rtol=0)
                        and np.allclose(self.base, original, atol=1/127, rtol=0)):
                    self.cache = self.saved[1]
            if self.mode == "SURFACE":
                mesh.calc_loop_triangles()
                self.triangles = vectors(mesh.loop_triangles, "vertices", np.int32)
                self.corner_vertices = vectors(mesh.loops, "vertex_index", np.int32, 1).ravel()
                self.area_floor = incident_areas(points, self.triangles) * 1e-6
            if self.mode == "SURFACE" and mesh.has_custom_normals:
                # A single unshaded copy supplies the true geometric turn for all keys.
                self.temp = mesh.copy()
                # In 4.4+ writing zeroes can leave authored directions in the
                # custom_normal attribute. Only strip it on the geometric copy.
                custom = self.temp.attributes.get("custom_normal")
                if custom is not None and bpy.app.version >= (4, 4, 0):
                    self.temp.attributes.remove(custom)
                else:
                    self.temp.normals_split_custom_set([(0., 0., 0.)] * len(self.base))
                self.temp.update()
                self.geometric = corner_vectors(self.temp)
            return
        key["static"] = key["name"] in self.static
        if key["static"]:
            return
        saved = self.cache.get(key["name"])
        if (saved and saved[0] == fingerprint(authored) and points.shape == authored.shape
                and np.allclose(points, authored, atol=2e-6, rtol=0)):
            rows = np.frombuffer(base64.b64decode(saved[1], validate=True), dtype=NORMAL_ROW)
            validate_normals(rows, len(points), True)
            key["cached_normals"] = rows
            return
        if self.temp is None:
            target = corner_vectors(mesh)
        else:
            self.temp.vertices.foreach_set("co", points.ravel())
            self.temp.update()
            target = rotate_normals(self.base, self.geometric, corner_vectors(self.temp))
        if not np.isfinite(target).all():
            raise ValueError(f"{key['name']}: non-finite target normal")
        values = packed(target @ self.inverse)
        # Avoid turning a one-step quantization difference into a full-face target.
        changed = np.flatnonzero((np.max(np.abs(values.astype(np.int16) - self.packed), axis=1) > 1)
                                 & np.any(values != 0, axis=1))
        if len(changed) and self.mode == "SURFACE":
            # Hide-part morphs can collapse a patch to one point. Its direction
            # is undefined and varies across Blender builds. Keep the authored
            # base normal there, without splitting shared corners on the rim.
            valid = incident_areas(points, self.triangles) > self.area_floor
            changed = changed[valid[self.corner_vertices[changed]]]
        if not len(changed):
            return
        rows = np.empty(len(changed), dtype=NORMAL_ROW)
        rows["index"], rows["normal"] = changed, values[changed]
        key["corner_normals"] = rows
        # Refine equivalence classes only at moving corners. Coincident normals at
        # rest may separate under one key, even on two initially coplanar faces.
        rgb = values[changed].astype(np.uint8).astype(np.uint64)
        code = (self.groups[changed] << 24) | (rgb[:, 0] << 16) | (rgb[:, 1] << 8) | rgb[:, 2]
        _, new = np.unique(code, return_inverse=True)
        self.groups[changed] = int(self.groups.max(initial=0)) + 1 + new

    def finish(self, result):
        result.update(normal_mode=NORMAL_MODES.index(self.mode), corner_groups=self.groups)

    def close(self):
        if self.temp is not None:
            bpy.data.meshes.remove(self.temp)


def bind_normals(shapes, ids, corners):
    if not shapes.get("normal_mode"):
        return
    for key in shapes["keys"][1:]:
        cached = key.pop("cached_normals", None)
        rows = key.pop("corner_normals", None)
        if cached is not None:
            rows, source = cached, ids
        else:
            source = corners
        if rows is None or not len(rows):
            continue
        at = np.searchsorted(rows["index"], source).clip(max=len(rows)-1)
        found = np.flatnonzero(rows["index"][at] == source)
        output = rows[at[found]].copy()
        output["index"] = found
        key["normals"] = output
