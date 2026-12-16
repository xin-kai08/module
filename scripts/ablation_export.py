"""Standard 3DGS PLY (degree 0-3), offline WebGL2 viewer with view-dependent colour, and a lateral-move video."""
import argparse, base64, json, re, subprocess, sys
from pathlib import Path
import numpy as np, torch
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scipy.spatial.transform import Rotation
from ablation_room import ROOT, C0, gpu, make_render

SH_GLSL = """
vec3 shade(vec3 d){
int id=int(splat),row=id/341,col=(id%341)*12;float c[48];
for(int i=0;i<12;i++){vec4 t=texelFetch(shTex,ivec2(col+i,row),0);c[4*i]=t.x;c[4*i+1]=t.y;c[4*i+2]=t.z;c[4*i+3]=t.w;}
float x=d.x,y=d.y,z=d.z,b[15];
b[0]=-.48860251*y;b[1]=.48860251*z;b[2]=-.48860251*x;
b[3]=1.09254843*x*y;b[4]=-1.09254843*y*z;b[5]=.94617470*z*z-.31539157;b[6]=-1.09254843*x*z;b[7]=.54627422*(x*x-y*y);
b[8]=-.59004359*y*(3.*x*x-y*y);b[9]=2.89061144*x*y*z;b[10]=-.45704580*y*(5.*z*z-1.);b[11]=.37317633*z*(5.*z*z-3.);
b[12]=-.45704580*x*(5.*z*z-1.);b[13]=1.44530572*z*(x*x-y*y);b[14]=-.59004359*x*(x*x-3.*y*y);
vec3 r=vec3(0.);for(int i=0;i<15;i++)r+=b[i]*((vec3(c[3*i],c[3*i+1],c[3*i+2])*255.-128.)/127.*SHRANGE);
return r;}
"""


def export(base, run, mesh, out):
    out.mkdir(parents=True, exist_ok=True)
    p = torch.load(run / "params.pt", map_location="cpu", weights_only=True)
    n = len(p["means"])
    dc = p["sh0"][:, 0] if "sh0" in p else (p["colors"].sigmoid() - 0.5) / C0
    rest = p["shN"] if "shN" in p else torch.zeros(n, 0, 3)
    q = torch.nn.functional.normalize(p["quats"])
    names = ["x", "y", "z", "nx", "ny", "nz", "f_dc_0", "f_dc_1", "f_dc_2"] + [f"f_rest_{i}" for i in range(rest.shape[1] * 3)]
    names += ["opacity", "scale_0", "scale_1", "scale_2", "rot_0", "rot_1", "rot_2", "rot_3"]
    table = torch.cat([p["means"], torch.zeros(n, 3), dc, rest.transpose(1, 2).reshape(n, -1), p["opacities"][:, None], p["scales"], q], 1)
    assert table.isfinite().all() and table.shape[1] == len(names)
    with (out / "scene.ply").open("wb") as f:
        f.write(("ply\nformat binary_little_endian 1.0\nelement vertex %d\n" % n + "".join(f"property float {k}\n" for k in names) + "end_header\n").encode())
        table.numpy().astype("<f4").tofile(f)
    q = q.numpy()
    L = Rotation.from_quat(q[:, [1, 2, 3, 0]]).as_matrix() * np.exp(p["scales"].numpy())[:, None]
    S = L @ L.transpose(0, 2, 1)
    data = np.column_stack([p["means"], S[:, 0], S[:, 1, 1:], S[:, 2, 2], 0.5 + C0 * dc.numpy(), p["opacities"].sigmoid(), np.arange(n)]).astype("<f4")
    cams = json.loads((base / "cameras.json").read_text()); (out / "cameras.json").write_text(json.dumps(cams))
    scale = json.loads((base / "depth.json").read_text())["median_z"]
    w, h, f = [cams[0][k] for k in ("width", "height", "f")]
    html = (ROOT / "outputs/ablation_room/source_snapshot/recon/viewer.html").read_text()
    def sub(a, b, count=1):
        nonlocal html
        assert html.count(a) == count, (a, html.count(a)); html = html.replace(a, b)
    sub("FLOAT,false,52,i*12)", "FLOAT,false,56,i*12)")
    sub("gl.vertexAttribDivisor(i,1)}", "gl.vertexAttribDivisor(i,1)}\ngl.enableVertexAttribArray(4);gl.vertexAttribPointer(4,1,gl.FLOAT,false,56,52);gl.vertexAttribDivisor(4,1);")
    sub("dot(u,C*u)+1.2,1.2", "dot(u,C*u)+.3,.3"); sub("dot(v,C*v)+1.2-xy*xy,1.2", "dot(v,C*v)+.3-xy*xy,.3")  # match gsplat eps2d
    sub("data.length/13", "data.length/14"); sub("j+=13", "j+=14"); sub("for(let j=0;j<13;j++)buf[13*i+j]=data[13*idx[i]+j]", "for(let j=0;j<14;j++)buf[14*i+j]=data[14*idx[i]+j]")
    if rest.shape[1] == 15:
        r = rest.reshape(n, 45).numpy(); lim = float(np.percentile(np.abs(r), 99.9))
        b = np.full((int(np.ceil(n / 341)) * 341, 48), 128, "u1")
        b[:n, :45] = np.clip(np.round(r / lim * 127) + 128, 1, 255)
        sub("layout(location=3) in vec4 color;", "layout(location=3) in vec4 color;layout(location=4) in float splat;uniform highp sampler2D shTex;")
        sub("void main(){\nvec3 p=V*(center-eye);", SH_GLSL.replace("SHRANGE", f"{lim:.8f}") + "void main(){\nvec3 p=V*(center-eye);")
        sub("rgba=color;", "rgba=vec4(max(color.rgb+shade(normalize(center-eye)),0.),color.a);")
        sub("const splatBuffer=", "const shBytes=Uint8Array.from(atob('SH_HERE'),c=>c.charCodeAt(0));gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,4092,shBytes.length/16368,0,gl.RGBA,gl.UNSIGNED_BYTE,shBytes);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.NEAREST);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.NEAREST);\nconst splatBuffer=")
    tokens = dict(FOCAL=float(f), HALFW=w / 2, HALFH=h / 2, WIDTH=w, HEIGHT=h, ASPECT_PCT=100 * w / h, SCENE_SCALE=scale, NEAR=scale * 0.01, CLIPX=w / f, CLIPY=h / f)
    html = re.sub(r"(?<![A-Z_.])(" + "|".join(tokens) + r")(?![A-Z_(])", lambda m: str(tokens[m.group()]), html)
    html = html.replace("POSES_HERE", json.dumps([[c["name"][:4], c["T_camera_world_3x4"]] for c in cams]))
    m = np.load(mesh)
    blocks = {"DATA_HERE": data, **{"MESH_" + k: m[k] for k in ("vertices", "faces", "colors")}}
    if rest.shape[1] == 15: blocks["SH_HERE"] = b
    html = re.sub("|".join(blocks), lambda x: base64.b64encode(blocks[x.group()].tobytes()).decode(), html)
    (out / "viewer.html").write_text(html)


@torch.no_grad()
def walk(base, runs, path, per=72):
    """Same sideways moves for several runs, stacked left to right."""
    cams = json.loads((base / "cameras.json").read_text()); w, h, f = [cams[0][k] for k in ("width", "height", "f")]
    scale = json.loads((base / "depth.json").read_text())["median_z"]
    intr = gpu([[[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]]])
    rs = [make_render({k: v.cuda() for k, v in torch.load(r / "params.pt", weights_only=True).items()}, intr, w, h) for r in runs]
    ids = [i for i, c in enumerate(cams) if c["split"] == "val"]
    ids = [ids[k] for k in np.linspace(1, len(ids) - 2, 6).round().astype(int)]
    pr = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w*len(rs)}x{h}", "-r", "24", "-i", "-", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE)
    for i in ids:
        for t in np.linspace(0, 2 * np.pi, per, endpoint=False):
            T = np.vstack([cams[i]["T_camera_world_3x4"], [0, 0, 0, 1]]); T[0, 3] += 0.1 * scale * np.sin(t)
            fr = torch.cat([r(gpu(T))[0][0].clamp(0, 1) for r in rs], 1)
            pr.stdin.write((fr * 255).byte().cpu().numpy().tobytes())
    pr.stdin.close(); assert pr.wait() == 0


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("--base", type=Path, required=True); a.add_argument("--run", type=Path, required=True)
    a.add_argument("--mesh", type=Path, required=True); a.add_argument("--out", type=Path, required=True); a = a.parse_args()
    export(a.base, a.run, a.mesh, a.out)
