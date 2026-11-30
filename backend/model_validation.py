"""Structural model validation for the CLI.

``p3d_validation.validate_p3d`` remains the strict gate for Studio's own
three-LOD GLB export.  This module validates arbitrary editable MLOD files and
performs a conservative header check on binarized ODOL files, so an agent can
verify an asset without launching the GUI.
"""
from __future__ import annotations

from base64 import b64encode
from io import BytesIO
import json
import math
from pathlib import Path
import struct

from errors import ERROR_CODES


def _issue(code, message, *, file=None, line=None, severity=None, details=None):
    return {
        "errorCode": code,
        "stage": "model",
        "severity": severity or ERROR_CODES[code][0],
        "message": str(message),
        "file": str(file) if file else None,
        "line": int(line) if line else None,
        "suggestedAction": ERROR_CODES[code][2],
        **({"details": details} if details else {}),
    }


def _string(data, offset):
    end = data.find(b"\0", offset, offset + 65536)
    if end < 0:
        raise ValueError("unterminated string")
    return data[offset:end].decode("ascii", errors="replace"), end + 1


def _validate_mlod(data, path, root=None):
    issues = []
    stream = BytesIO(data)

    def read(size):
        value = stream.read(size)
        if len(value) != size:
            raise ValueError("truncated file")
        return value

    def unpack(layout):
        return struct.unpack(layout, read(struct.calcsize(layout)))

    magic, version, count = unpack("<4sII")
    if magic != b"MLOD" or version != 257:
        return None, [_issue("P3D_INVALID", "Expected an MLOD version 257 header.", file=path)]
    if not 1 <= count <= 1024:
        return None, [_issue("P3D_INVALID", f"Unsupported MLOD LOD count: {count}", file=path)]

    lods = []
    all_textures = set()
    for index in range(count):
        try:
            lod_magic, major, minor, points, normals, faces, flags = unpack("<4s6I")
        except ValueError as error:
            return None, [_issue("P3D_INVALID", f"LOD {index}: {error}", file=path)]
        if (lod_magic, major, minor) != (b"P3DM", 28, 256):
            issues.append(_issue("P3D_INVALID", f"LOD {index}: expected P3DM 28.256.", file=path))
            return None, issues
        if not 1 <= points <= 65535 or not 1 <= normals <= 65535 or faces > 1_000_000:
            issues.append(_issue("P3D_INVALID", f"LOD {index}: invalid point/normal/face counts.", file=path,
                                 details={"points": points, "normals": normals, "faces": faces}))
            return None, issues

        positions = bytearray()
        try:
            for _ in range(points):
                point = read(16)
                if not all(map(math.isfinite, struct.unpack_from("<3f", point))):
                    raise ValueError("non-finite vertex")
                positions.extend(point[:12])
            for _ in range(normals):
                if not all(map(math.isfinite, unpack("<3f"))):
                    raise ValueError("non-finite normal")
        except (ValueError, struct.error) as error:
            return None, issues + [_issue("P3D_INVALID", f"LOD {index}: {error}", file=path)]

        used = set()
        textures = set()
        triangles = 0
        for _ in range(faces):
            try:
                corners, = unpack("<I")
                if corners not in (3, 4):
                    raise ValueError(f"face with {corners} corners")
                vertices = []
                triangles += 1 if corners == 3 else 2
                for _ in range(corners):
                    vertex, normal, u, v = unpack("<IIff")
                    if vertex >= points or normal >= normals:
                        raise ValueError("face index out of range")
                    if not all(map(math.isfinite, (u, v))):
                        raise ValueError("non-finite UV")
                    vertices.append(vertex)
                    used.add(vertex)
                read((4 - corners) * 16 + 4)
                texture, offset = _string(data, stream.tell())
                stream.seek(offset)
                material, offset = _string(data, stream.tell())
                stream.seek(offset)
                if texture:
                    textures.add(texture)
                    all_textures.add(texture)
            except (ValueError, struct.error) as error:
                return None, issues + [_issue("P3D_INVALID", f"LOD {index}: {error}", file=path)]

        try:
            if read(4) != b"TAGG":
                raise ValueError("missing TAGG marker")
            while True:
                read(1)
                name, offset = _string(data, stream.tell())
                stream.seek(offset)
                size, = unpack("<I")
                read(size)
                if name == "#EndOfFile#":
                    break
            resolution, = unpack("<f")
            if not math.isfinite(resolution):
                raise ValueError("non-finite resolution")
        except (ValueError, struct.error) as error:
            return None, issues + [_issue("P3D_INVALID", f"LOD {index}: {error}", file=path)]

        if len(used) != points:
            issues.append(_issue("MODEL_INVALID",
                                 f"LOD {index}: {points - len(used)} vertices are not used by any face.",
                                 file=path, severity="warning"))
        for texture in sorted(textures):
            if not texture.lower().endswith(".paa"):
                issues.append(_issue("MODEL_INVALID",
                                     f"LOD {index}: texture does not use .paa: {texture}",
                                     file=path, severity="warning"))
        lods.append({
            "index": index,
            "resolution": resolution,
            "vertices": points,
            "normals": normals,
            "faces": faces,
            "triangles": triangles,
            "textures": sorted(textures),
            "positions": b64encode(bytes(positions)).decode("ascii"),
        })

    if stream.read(1):
        issues.append(_issue("P3D_INVALID", "Unexpected trailing bytes after the last LOD.", file=path))
    if root:
        missing = _missing_textures(root, path, all_textures)
        for value in missing:
            issues.append(_issue("RESOURCE_MISSING", f"Texture not found locally: {value}", file=path))
    return {"format": "MLOD", "version": version, "lodCount": count, "lods": lods,
            "textures": sorted(all_textures)}, issues


def _validate_odol(data, path):
    if len(data) < 12:
        return None, [_issue("P3D_INVALID", "ODOL file is truncated.", file=path)]
    magic, version, count = struct.unpack_from("<4sII", data)
    if magic != b"ODOL" or version not in (53, 54, 55, 56):
        return None, [_issue("P3D_INVALID", f"Unsupported ODOL header: {magic!r} v{version}", file=path)]
    if not 1 <= count <= 1024:
        return None, [_issue("P3D_INVALID", f"Unsupported ODOL LOD count: {count}", file=path)]
    issues = [_issue("MODEL_INVALID",
                     "ODOL validation is header-only in the CLI. Use the GUI P3D viewer for geometry inspection.",
                     file=path, severity="warning")]
    return {"format": "ODOL", "version": version, "lodCount": count, "validationLevel": "header",
            "lods": [], "textures": []}, issues


def _missing_textures(root, model, textures):
    root = Path(root).resolve()
    missing = []
    for texture in textures:
        relative = texture.replace("/", "\\").lstrip("\\")
        candidates = [root / relative, model.parent / relative]
        if "\\" in relative:
            _, tail = relative.split("\\", 1)
            candidates.append(root / tail)
            candidates.append(model.parent / tail)
        if not any(path.is_file() for path in candidates):
            missing.append(texture)
    return missing


def validate_model(value, root=None):
    path = Path(value)
    if path.suffix.lower() != ".p3d" or not path.is_file():
        return {"schemaVersion": "1.0.0", "path": str(path), "valid": False,
                "format": None, "lods": [], "issues": [
                    _issue("MODEL_NOT_FOUND", "Choose an existing .p3d file.", file=path)]}
    size = path.stat().st_size
    if size > 64 * 1024**2:
        return {"schemaVersion": "1.0.0", "path": str(path), "valid": False,
                "format": None, "lods": [], "issues": [
                    _issue("P3D_INVALID", "Model exceeds the 64 MB validation limit.", file=path)]}
    data = path.read_bytes()
    signature = data[:4]
    if signature == b"MLOD":
        details, issues = _validate_mlod(data, path, root)
    elif signature == b"ODOL":
        details, issues = _validate_odol(data, path)
    else:
        details, issues = None, [_issue("P3D_INVALID", f"Unknown P3D signature: {signature!r}", file=path)]
    errors = [item for item in issues if item["severity"] == "error"]
    warnings = [item for item in issues if item["severity"] == "warning"]
    result = {
        "schemaVersion": "1.0.0",
        "path": str(path.resolve()),
        "valid": details is not None and not errors,
        "size": size,
        "format": details.get("format") if details else None,
        "validationLevel": (details or {}).get("validationLevel", "full"),
        "lodCount": (details or {}).get("lodCount", 0),
        "lods": (details or {}).get("lods", []),
        "textures": (details or {}).get("textures", []),
        "summary": {"errors": len(errors), "warnings": len(warnings)},
        "issues": issues,
    }
    return result


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    parser.add_argument("--root")
    args = parser.parse_args(argv)
    result = validate_model(args.path, args.root)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
