"""Version 1 of the embedded World ShapeKeySystem block. All scalars are little-endian."""
import io
import struct
import zlib

import numpy as np


MAGIC = b"MHWKEYS\0"
VERSION = 1
NORMAL_VERSION = 2
NORMAL_MODES = ("STATIC", "SURFACE", "BLENDER")
NORMAL_HEADER = struct.Struct("<BI")
NORMAL_ROW = np.dtype([("index", "<u4"), ("normal", "i1", (3,))])
MAX_FILE = 512 * 1024 * 1024
HEADER = struct.Struct("<IQI")           # version, payload bytes, CRC32
COUNT = struct.Struct("<I")
NAME_LENGTH = struct.Struct("<H")
MESH = struct.Struct("<5If")             # ordinal, vertices, keys, masks, relative, eval_time
KEY = struct.Struct("<Ii4fBBI")          # parent, mask, frame, min, max, value, curve, mute, rows
ROW = np.dtype([("index", "<u4"), ("delta", "<f4", (3,))])
CURVES = ("KEY_LINEAR", "KEY_CARDINAL", "KEY_CATMULL_ROM", "KEY_BSPLINE")


def validate_normals(rows, vertices, allowed):
    ids = rows["index"]
    if (rows.dtype != NORMAL_ROW or len(rows) > vertices or
            (len(rows) and (not allowed or ids[-1] >= vertices or
             (ids[1:] <= ids[:-1]).any() or (rows["normal"] == -128).any() or
             (np.abs(rows["normal"]).max(axis=1) < 70).any()))):
        raise ValueError("Invalid MHWKEYS normals")


def write_name(stream, name):
    raw = name.encode("utf-8")
    if not 0 < len(raw) <= 63 or b"\0" in raw:
        raise ValueError("Invalid UTF-8 key or mask name")
    stream.write(NAME_LENGTH.pack(len(raw)))
    stream.write(raw)


def write_block(file, mesh_dict):
    meshes = [mesh for entries in mesh_dict.values() for mesh in entries]
    keyed = [(i, mesh.shapeKeys) for i, mesh in enumerate(meshes) if mesh.shapeKeys]
    if not keyed:
        return
    version = NORMAL_VERSION if any(s.get("normal_mode", 0) for _, s in keyed) else VERSION
    stream = io.BytesIO()
    stream.write(COUNT.pack(len(keyed)))
    for ordinal, shapes in keyed:
        keys, masks = shapes["keys"], shapes["masks"]
        if (not 1 <= len(keys) <= 32767 or len(masks) > len(keys)
                or len({k["name"] for k in keys}) != len(keys)
                or len({name for name, _ in masks}) != len(masks)
                or not np.isfinite(shapes["time"]) or not 1 <= shapes["vertices"] <= 65535):
            raise ValueError("Invalid MHWKEYS mesh or duplicate name")
        stream.write(MESH.pack(ordinal, shapes["vertices"], len(keys), len(masks),
                               shapes["relative"], shapes["time"]))
        mode = shapes.get("normal_mode", 0)
        if version == NORMAL_VERSION:
            if not 0 <= mode < len(NORMAL_MODES):
                raise ValueError("Invalid MHWKEYS normal mode")
            stream.write(bytes([mode]))
        for name, weights in masks:
            if len(weights) != shapes["vertices"] or not np.isfinite(weights).all() or ((weights < 0) | (weights > 1)).any():
                raise ValueError("Invalid MHWKEYS mask")
            write_name(stream, name)
            stream.write(weights.astype("<f4", copy=False).tobytes())
        for i, key in enumerate(keys):
            if (not np.isfinite([key["frame"], key["min"], key["max"], key["value"]]).all()
                    or key["min"] > key["max"] or not 0 <= key["parent"] < len(keys)
                    or not -1 <= key["mask"] < len(masks) or key["mute"] not in (0, 1)
                    or not 0 <= key["curve"] < len(CURVES)
                    or (not shapes["relative"] and i and key["frame"] <= keys[i - 1]["frame"])):
                raise ValueError("Invalid MHWKEYS target or absolute frame order")
            write_name(stream, key["name"])
            rows = key["rows"]
            ids = rows["index"]
            if (rows.dtype != ROW or (not i and len(rows)) or len(rows) > shapes["vertices"]
                    or (len(rows) and (ids[-1] >= shapes["vertices"] or (ids[1:] <= ids[:-1]).any()
                                       or not np.isfinite(rows["delta"]).all()))):
                raise ValueError("Invalid MHWKEYS vertex delta")
            if file.tell() + 8 + HEADER.size + stream.tell() + KEY.size + rows.nbytes > MAX_FILE:
                raise ValueError("Shape-key MOD3 exceeds 512 MiB")
            stream.write(KEY.pack(key["parent"], key["mask"], key["frame"], key["min"],
                                  key["max"], key["value"], key["curve"], key["mute"], len(rows)))
            stream.write(rows.tobytes())
            if version == NORMAL_VERSION:
                static = bool(key.get("static", False))
                normals = key.get("normals")
                if normals is None:
                    normals = np.empty(0, dtype=NORMAL_ROW)
                validate_normals(normals, shapes["vertices"], i and mode and not static)
                stream.write(NORMAL_HEADER.pack(static, len(normals)))
                stream.write(normals.tobytes())
                if file.tell() + 8 + HEADER.size + stream.tell() > MAX_FILE:
                    raise ValueError("Shape-key MOD3 exceeds 512 MiB")
    data = stream.getbuffer()
    file.write(MAGIC)
    file.write(HEADER.pack(version, len(data), zlib.crc32(data)))
    file.write(data)


class Reader:
    def __init__(self, data):
        self.data = memoryview(data)
        self.pos = 0

    def take(self, size):
        end = self.pos + size
        if end > len(self.data):
            raise ValueError("Truncated MOD3 shape key payload")
        part = self.data[self.pos:end]
        self.pos = end
        return part

    def unpack(self, layout):
        return layout.unpack(self.take(layout.size))

    def name(self):
        size, = self.unpack(NAME_LENGTH)
        if not 0 < size <= 63:
            raise ValueError("Invalid MOD3 shape key or mask name length")
        name = self.take(size).tobytes().decode("utf-8")
        if "\0" in name:
            raise ValueError("Invalid MOD3 shape key or mask name")
        return name


def read_block(file, offset, vertex_counts):
    """Return records indexed by the original on-disk mesh header ordinal."""
    length = file.seek(0, 2)
    if offset > length:
        return {}
    file.seek(offset)
    magic = file.read(len(MAGIC))
    if magic != MAGIC:
        if magic and MAGIC.startswith(magic):
            raise ValueError("Truncated MHWKEYS signature")
        return {}
    if length > MAX_FILE:
        raise ValueError("Shape-key MOD3 exceeds 512 MiB")
    header = file.read(HEADER.size)
    if len(header) != HEADER.size:
        raise ValueError("Truncated MHWKEYS header")
    version, size, checksum = HEADER.unpack(header)
    if version not in (VERSION, NORMAL_VERSION):
        raise ValueError(f"Unsupported MHWKEYS version {version}")
    start = file.tell()
    if file.seek(0, 2) - start != size:
        raise ValueError("Invalid MHWKEYS payload length")
    file.seek(start)
    data = file.read(size)
    if zlib.crc32(data) != checksum:
        raise ValueError("MHWKEYS checksum mismatch")

    reader = Reader(data)
    count, = reader.unpack(COUNT)
    result = {}
    if count > len(vertex_counts):
        raise ValueError("Invalid MHWKEYS mesh count")
    for _ in range(count):
        ordinal, verts, nkeys, nmasks, relative, time = reader.unpack(MESH)
        if (ordinal >= len(vertex_counts) or ordinal in result or verts != vertex_counts[ordinal]
                or not verts or not 1 <= nkeys <= 32767 or nmasks > nkeys
                or relative > 1 or not np.isfinite(time)):
            raise ValueError("Invalid MHWKEYS mesh record")
        mode = reader.take(1)[0] if version == NORMAL_VERSION else 0
        if mode >= len(NORMAL_MODES):
            raise ValueError("Invalid MHWKEYS normal mode")
        masks, keys = [], []
        names = set()
        for _ in range(nmasks):
            name = reader.name()
            weights = np.frombuffer(reader.take(4 * verts), dtype="<f4")
            if name in names or not np.isfinite(weights).all() or ((weights < 0) | (weights > 1)).any():
                raise ValueError("Invalid MHWKEYS mask")
            names.add(name)
            masks.append((name, weights))
        names.clear()
        for i in range(nkeys):
            name = reader.name()
            parent, mask, frame, low, high, value, curve, mute, nrows = reader.unpack(KEY)
            if ((not relative and i and frame <= keys[-1]["frame"])
                    or name in names or parent >= nkeys or not -1 <= mask < nmasks
                    or curve >= len(CURVES) or mute > 1 or nrows > verts or (i == 0 and nrows)
                    or not np.isfinite([frame, low, high, value]).all() or low > high):
                raise ValueError("Invalid MHWKEYS target")
            names.add(name)
            rows = np.frombuffer(reader.take(ROW.itemsize * nrows), dtype=ROW)
            ids = rows["index"]
            if nrows and (ids[-1] >= verts or (ids[1:] <= ids[:-1]).any()
                          or not np.isfinite(rows["delta"]).all()):
                raise ValueError("Invalid MHWKEYS vertex delta")
            keys.append(dict(name=name, parent=parent, mask=mask, frame=frame, min=low,
                             max=high, value=value, curve=curve, mute=bool(mute), rows=rows))
            if version == NORMAL_VERSION:
                static, count_normals = reader.unpack(NORMAL_HEADER)
                if static > 1 or count_normals > verts:
                    raise ValueError("Invalid MHWKEYS normal count")
                normals = np.frombuffer(reader.take(count_normals * NORMAL_ROW.itemsize), dtype=NORMAL_ROW)
                validate_normals(normals, verts, i and mode and not static)
                keys[-1].update(static=bool(static), normals=normals)
        result[ordinal] = dict(normal_mode=mode, vertices=verts, relative=bool(relative), time=time, keys=keys, masks=masks)
    if reader.pos != len(data):
        raise ValueError("Unexpected bytes in MHWKEYS")
    return result
