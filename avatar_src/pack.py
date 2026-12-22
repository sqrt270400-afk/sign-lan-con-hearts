"""Offline conversion of the CC0 TalkingHead MPFB rig, retaining its skin weights and morphs."""
from pathlib import Path
import gzip
import hashlib
import io
import json
import struct
import sys

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
source = Path(sys.argv[1]).read_bytes()
if hashlib.sha256(source).hexdigest() != "63c645a2a863b9972e9a9c2ed576a1de4c390b8475508e1473e69c87a3ee299c":
    raise ValueError("Wrong MPFB revision")
size = struct.unpack_from("<I", source, 12)[0]
doc = json.loads(source[20:20 + size])
types = {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}


def view(i):
    v = doc["bufferViews"][i]
    offset = size + 28 + v.get("byteOffset", 0)
    return source[offset:offset + v["byteLength"]]


def read(i):
    a = doc["accessors"][i]
    if "sparse" not in a:
        return np.frombuffer(view(a["bufferView"]), types[a["componentType"]]).reshape(a["count"], -1)
    s = a["sparse"]
    ind = np.frombuffer(view(s["indices"]["bufferView"]), types[s["indices"]["componentType"]])
    values = np.zeros((a["count"], 3), dtype="f")
    values[ind] = np.frombuffer(view(s["values"]["bufferView"]), "f").reshape(-1, 3)
    return values


# Paired action units are combined once, not on every animation frame.
channels = ["browInnerUp browOuterUp", "browDown", "eyeBlink", "mouthSmile",
            "jawOpen", "mouthPucker", "eyeWide", "mouthFrown", "eyeSquint"]
skin = doc["skins"][0]
joints = np.array(skin["joints"])
centers = np.zeros((67, 3), "f")
for j, a in zip(joints, read(skin["inverseBindMatrices"])):
    centers[j] = np.linalg.inv(a.reshape(4, 4).T)[:3, 3]
out = bytearray(b"ZY03" + centers.tobytes())
for i, mesh in enumerate(doc["meshes"]):
    p = mesh["primitives"][0]
    a = {k: read(v) for k, v in p["attributes"].items()}
    idx = read(p["indices"]).reshape(-1, 3)
    positions = a["POSITION"]
    # Keep the dressed waist-up view, including both hands in the bind pose.
    idx = idx[positions[idx, 1].max(1) > 0.89]
    keep, inverse = np.unique(idx.ravel(), return_inverse=True)
    floats = np.column_stack([positions, a["NORMAL"], a["TEXCOORD_0"], a["WEIGHTS_0"]])[keep]
    vertices = np.column_stack([floats.astype("f").view("u1"), joints[a["JOINTS_0"][keep]].astype("u1")])
    dim = [2048, 1024, 512, 1, 1, 1024, 256, 128][i]
    tex = doc["materials"][i]["pbrMetallicRoughness"].get("baseColorTexture")
    if tex:
        image = doc["images"][doc["textures"][tex["index"]]["source"]]
        with Image.open(io.BytesIO(view(image["bufferView"]))) as im:
            rgba = im.convert("RGBA").resize((dim, dim), Image.Resampling.LANCZOS).tobytes()
    else:
        rgba = bytes([65, 42, 36, 255] if i == 3 else [40, 24, 23, 255])
    assert len(keep) <= 18000 and vertices.shape[1] == 52
    out.extend(struct.pack("<III", len(keep), inverse.size, dim))
    out.extend(vertices.tobytes())
    out.extend(inverse.astype("i").tobytes())
    out.extend(rgba)
    shapes = dict(zip(mesh.get("extras", {}).get("targetNames", []), p.get("targets", [])))
    for channel in channels:
        deltas = np.zeros((len(keep), 6), "f")
        for name, shape in shapes.items():
            if name.removesuffix("Left").removesuffix("Right") in channel.split():
                deltas += np.column_stack([read(shape[k]) for k in ("POSITION", "NORMAL")])[keep]
        ids = np.where(np.any(abs(deltas) > 0.000001, axis=1))[0]
        out.extend(struct.pack("<I", len(ids)))
        out.extend(np.column_stack([ids.astype("i").view("f"), deltas[ids]]).tobytes())
    print(mesh["name"], len(keep), inverse.size // 3)
assert len(out) < 36 * 1024**2
dest = ROOT / "web" / "avatar" / "female.bin.gz"
dest.parent.mkdir(exist_ok=True, parents=True)
packed = gzip.compress(out, compresslevel=6, mtime=0)
dest.with_suffix(".tmp").write_bytes(packed)
dest.with_suffix(".tmp").replace(dest)
print(dest, len(out), len(packed), hashlib.sha256(dest.read_bytes()).hexdigest())
