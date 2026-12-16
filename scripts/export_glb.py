"""Convert a PLY mesh to a web-friendly GLB (glTF binary) with vertex colors.

Steps: optional quadric decimation to a triangle budget, optional similarity
transform (--alignment, to show a mesh from an SfM world in the ARKitScenes world
next to the other models), rotation so the scene's up axis becomes glTF's +Y,
sRGB -> linear vertex colors (glTF COLOR_0 is linear), export with trimesh, then
attach an unlit material so viewers show the captured colors instead of re-lighting
them. The input PLY is not modified.
"""
import argparse
import json
import struct

import numpy as np
import trimesh

from tsdf_common import cli_path, load_alignment, read_mesh, show_path

# Rotation that maps a Z-up world to glTF's Y-up: (x, y, z) -> (x, z, -y)
Z_UP_TO_Y_UP = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=float)


def srgb_to_linear(srgb):
    srgb = np.clip(srgb, 0.0, 1.0)
    return np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)


def add_unlit_material(glb_bytes):
    """Give every primitive one KHR_materials_unlit material (PBR fallback: non-metal)."""
    magic, _, _ = struct.unpack_from('<4sII', glb_bytes, 0)
    json_len, json_type = struct.unpack_from('<I4s', glb_bytes, 12)
    if magic != b'glTF' or json_type != b'JSON':
        raise ValueError('Unexpected GLB layout from trimesh')
    gltf = json.loads(glb_bytes[20:20 + json_len])
    rest = glb_bytes[20 + json_len:]
    gltf['materials'] = [{
        'name': 'vertex_color_unlit',
        'pbrMetallicRoughness': {'baseColorFactor': [1, 1, 1, 1], 'metallicFactor': 0.0,
                                 'roughnessFactor': 1.0},
        'extensions': {'KHR_materials_unlit': {}}}]
    gltf['extensionsUsed'] = sorted(set(gltf.get('extensionsUsed', [])) | {'KHR_materials_unlit'})
    for mesh in gltf.get('meshes', []):
        for primitive in mesh['primitives']:
            primitive['material'] = 0
    chunk = json.dumps(gltf, separators=(',', ':')).encode('utf-8')
    chunk += b' ' * (-len(chunk) % 4)
    header = struct.pack('<4sII', b'glTF', 2, 12 + 8 + len(chunk) + len(rest))
    return header + struct.pack('<I4s', len(chunk), b'JSON') + chunk + rest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=cli_path, required=True)
    parser.add_argument('--output', type=cli_path, required=True)
    parser.add_argument('--target-triangles', type=int, default=300000)
    parser.add_argument('--up-axis', choices=['y', 'z'], required=True,
                        help='Up axis of the input world (after --alignment); z is rotated to glTF +Y')
    parser.add_argument('--alignment', type=cli_path, default=None,
                        help='alignment.json from align_to_arkit.py: map an SfM-world mesh into '
                             'the ARKitScenes world (metres, Z up) first')
    args = parser.parse_args()
    src, dst = args.input, args.output
    record = dst.with_suffix('.json')
    for path in (dst, record):
        if path.exists():
            raise FileExistsError(f'Refusing to overwrite {show_path(path)}')

    mesh = read_mesh(src)
    before = len(mesh.triangles)
    if before > args.target_triangles:
        mesh = mesh.simplify_quadric_decimation(target_number_of_triangles=args.target_triangles)
    mesh.remove_unreferenced_vertices()
    vertices = np.asarray(mesh.vertices)
    if args.alignment:
        _, sim3 = load_alignment(args.alignment)
        vertices = vertices @ sim3[:3, :3].T + sim3[:3, 3]
    if args.up_axis == 'z':
        vertices = vertices @ Z_UP_TO_Y_UP.T
    colors = None
    if mesh.has_vertex_colors():
        linear = srgb_to_linear(np.asarray(mesh.vertex_colors))
        rgb = np.round(linear * 255.0).astype(np.uint8)
        colors = np.concatenate([rgb, np.full((len(rgb), 1), 255, np.uint8)], axis=1)
    out = trimesh.Trimesh(vertices=vertices, faces=np.asarray(mesh.triangles),
                          vertex_colors=colors, process=False)
    dst.parent.mkdir(parents=True, exist_ok=True)
    glb = add_unlit_material(out.export(file_type='glb'))
    partial = dst.with_name(dst.name + '.partial')
    partial.write_bytes(glb)
    partial.replace(dst)
    info = {'input': show_path(src), 'output': show_path(dst),
            'triangles_before': before, 'triangles_after': len(out.faces),
            'has_vertex_colors': colors is not None,
            'color_space': 'linear (converted from sRGB)' if colors is not None else None,
            'material': 'KHR_materials_unlit (fallback: metallic 0, roughness 1)',
            'alignment': show_path(args.alignment) if args.alignment else None,
            'up_axis_in': args.up_axis, 'bytes': dst.stat().st_size}
    record.write_text(json.dumps(info, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(info, indent=2))


if __name__ == '__main__':
    main()
