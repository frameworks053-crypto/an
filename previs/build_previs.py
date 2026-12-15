"""YBM 부스터 15초 9:16 회색 previs 생성 스크립트.

실행:  python build_previs.py <cut번호 1~4> <출력폴더>
  - bpy(Blender as Python module) 필요. Blender 안에서는:
    blender -b -P build_previs.py -- <cut> <outdir>
  - 결과: <outdir>/ybm_previs_cutN.blend, <outdir>/frames_cutN/*.png
    (MP4 인코딩은 render_all.sh에서 ffmpeg로 처리)
"""
import math
import os
import random
import sys

import bpy  # bmesh보다 먼저 import해야 함 (bpy 모듈 모드)
import bmesh
from mathutils import Vector, Euler

FPS = 24
FRAMES = 120  # 현재 컷 길이 (reset_scene에서 CUT_FRAMES로 설정)
CUT_FRAMES = {1: 72, 2: 84, 3: 108, 4: 96}  # 총 360f = 15초
RING_SPEED = math.radians(60) / 120  # 종이 원 회전 속도 (rad/frame), 컷 길이와 무관하게 유지
RES = (1080, 1920)

# 공용 배치 상수 (m). 캐릭터는 +Y(책상 쪽)를 바라보고 앉아 있음.
DESK_TOP_Z = 0.75
CHAR_Y = -0.55                      # 의자/골반 위치
HEAD = Vector((0.0, -0.48, 1.17))   # 머리 중심


# ---------------------------------------------------------------- helpers
def reset_scene(cut):
    global FRAMES
    FRAMES = CUT_FRAMES[cut]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.name = f"Cut{cut}"
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.render.resolution_x, sc.render.resolution_y = RES
    sc.render.resolution_percentage = 100
    sc.render.fps = FPS
    sc.frame_start, sc.frame_end = 1, FRAMES
    sh = sc.display.shading
    sh.light = "STUDIO"
    sh.color_type = "OBJECT"        # 오브젝트별 회색 톤 구분
    sh.show_shadows = True
    sh.show_cavity = True
    sh.show_object_outline = True
    sc.display.render_aa = "8"
    world = bpy.data.worlds.new("PrevisWorld")
    world.color = (0.32, 0.32, 0.32)
    sc.world = world
    # 프레임/컷 번호 번인
    r = sc.render
    r.use_stamp = True
    for attr in ("use_stamp_date", "use_stamp_time", "use_stamp_render_time",
                 "use_stamp_camera", "use_stamp_lens", "use_stamp_scene",
                 "use_stamp_filename", "use_stamp_memory", "use_stamp_hostname"):
        if hasattr(r, attr):
            setattr(r, attr, False)
    r.use_stamp_frame = True
    r.use_stamp_note = True
    r.stamp_font_size = 36
    return sc


def link(obj, parent=None, gray=0.6):
    bpy.context.scene.collection.objects.link(obj)
    obj.color = (gray, gray, gray, 1.0)
    if parent is not None:
        obj.parent = parent
    return obj


def mesh_obj(name, build, parent=None, gray=0.6):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    build(bm)
    bm.to_mesh(me)
    bm.free()
    return link(bpy.data.objects.new(name, me), parent, gray)


def box(name, size, loc, rot=(0, 0, 0), parent=None, gray=0.6):
    o = mesh_obj(name, lambda bm: bmesh.ops.create_cube(bm, size=1.0), parent, gray)
    o.scale = size
    o.location = loc
    o.rotation_euler = rot
    return o


def cylinder(name, r, depth, loc, rot=(0, 0, 0), parent=None, gray=0.6, r2=None, seg=24):
    def b(bm):
        bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r,
                              radius2=r if r2 is None else r2, depth=depth)
    o = mesh_obj(name, b, parent, gray)
    o.location = loc
    o.rotation_euler = rot
    return o


def sphere(name, r, loc, parent=None, gray=0.6):
    o = mesh_obj(name, lambda bm: bmesh.ops.create_uvsphere(
        bm, u_segments=24, v_segments=12, radius=r), parent, gray)
    o.location = loc
    return o


def capsule(name, p1, p2, r, parent=None, gray=0.55):
    """p1→p2 사이 캡슐 (구를 늘려서 만든 단일 메시)."""
    p1, p2 = Vector(p1), Vector(p2)
    d = p2 - p1
    half = d.length / 2

    def b(bm):
        bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=r)
        for v in bm.verts:
            v.co.z += half if v.co.z > 1e-5 else (-half if v.co.z < -1e-5 else 0)
    o = mesh_obj(name, b, parent, gray)
    o.location = (p1 + p2) / 2
    o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    return o


def plane(name, w, h, parent=None, gray=0.9):
    def b(bm):
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
        for v in bm.verts:
            v.co.x *= w
            v.co.y *= h
    return mesh_obj(name, b, parent, gray)


def empty(name, loc=(0, 0, 0), parent=None):
    e = bpy.data.objects.new(name, None)
    e.empty_display_size = 0.2
    e.location = loc
    return link(e, parent)


def camera(name, lens, loc, target=None):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.sensor_fit = "VERTICAL"
    cd.sensor_height = 36.0  # 풀프레임을 세로로 세운 9:16 촬영 기준(긴 변 36mm가 세로)
    cd.sensor_width = 24.0
    cd.clip_start = 0.02
    cd.clip_end = 200
    cam = link(bpy.data.objects.new(name, cd))
    cam.location = loc
    if target is not None:
        look_at(cam, target)
    bpy.context.scene.camera = cam
    return cam


def look_at(obj, target):
    d = Vector(target) - Vector(obj.location)
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def key(obj, path, frame, value=None, interp=None, easing=None):
    if value is not None:
        setattr(obj, path, value)
    obj.keyframe_insert(data_path=path, frame=frame)
    if interp:
        for fc in fcurves_of(obj):
            if fc.data_path == path:
                for kp in fc.keyframe_points:
                    if abs(kp.co.x - frame) < 1e-4:
                        kp.interpolation = interp
                        if easing:
                            kp.easing = easing


def fcurves_of(obj):
    """Blender 4.x(action.fcurves) / 5.x(layered action) 모두 대응."""
    ad = obj.animation_data
    if not ad or not ad.action:
        return []
    act = ad.action
    if hasattr(act, "fcurves") and len(getattr(act, "fcurves", [])):
        return list(act.fcurves)
    out = []
    for layer in getattr(act, "layers", []):
        for strip in layer.strips:
            slot = ad.action_slot
            cb = strip.channelbag(slot) if slot else None
            if cb:
                out.extend(cb.fcurves)
    return out


def set_linear(obj):
    for fc in fcurves_of(obj):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


# ---------------------------------------------------------------- set pieces
def build_floor():
    return plane("Floor", 30, 30, gray=0.45)


def build_desk(parent=None):
    g = 0.62
    top = box("Desk_Top", (1.2, 0.6, 0.04), (0, 0, DESK_TOP_Z - 0.02), parent=parent, gray=g)
    for i, (x, y) in enumerate([(-0.56, -0.26), (0.56, -0.26), (-0.56, 0.26), (0.56, 0.26)]):
        box(f"Desk_Leg{i}", (0.04, 0.04, DESK_TOP_Z - 0.04), (x, y, (DESK_TOP_Z - 0.04) / 2),
            parent=parent, gray=g)
    return top


def build_chair(parent=None):
    g = 0.5
    y = CHAR_Y
    box("Chair_Seat", (0.45, 0.45, 0.05), (0, y, 0.43), parent=parent, gray=g)
    box("Chair_Back", (0.45, 0.04, 0.5), (0, y - 0.22, 0.7), parent=parent, gray=g)
    for i, (dx, dy) in enumerate([(-0.2, -0.2), (0.2, -0.2), (-0.2, 0.2), (0.2, 0.2)]):
        box(f"Chair_Leg{i}", (0.035, 0.035, 0.41), (dx, y + dy, 0.205), parent=parent, gray=g)


def build_lamp(parent=None):
    """스탠드: 컷1 카메라(정면, -Y 방향을 봄) 기준 화면 왼쪽 = +X."""
    g = 0.4
    # 플로어 스탠드: 캐릭터 오른쪽 뒤(+X,-Y). 컷1 화면 왼쪽, 컷2에선 머리 뒤로 빠져 얼굴을 안 가림
    bx, by = 0.36, -0.82
    cylinder("Lamp_Base", 0.14, 0.03, (bx, by, 0.015), parent=parent, gray=g)
    capsule("Lamp_Pole", (bx, by, 0.03), (bx, by, 1.5), 0.015, parent=parent, gray=g)
    capsule("Lamp_Arm", (bx, by, 1.5), (bx - 0.12, by + 0.14, 1.56), 0.012, parent=parent, gray=g)
    cylinder("Lamp_Shade", 0.11, 0.15, (bx - 0.15, by + 0.18, 1.5), rot=(math.radians(-25), math.radians(-15), 0),
             parent=parent, gray=g, r2=0.03)


def build_mannequin(parent=None):
    """앉은 마네킹(캡슐 프록시). +Y(책상)를 바라봄. 반환: 루트 empty."""
    root = empty("Mannequin", (0, 0, 0), parent)
    cx, cy = 0.0, CHAR_Y
    g = 0.72
    capsule("M_Pelvis", (cx - 0.1, cy, 0.5), (cx + 0.1, cy, 0.5), 0.09, root, g)
    capsule("M_Torso", (cx, cy, 0.56), (cx, cy + 0.04, 0.95), 0.13, root, g)
    capsule("M_Neck", (cx, cy + 0.05, 1.0), (cx, cy + 0.06, 1.07), 0.045, root, g)
    sphere("M_Head", 0.1, HEAD, root, g)
    for s, side in ((-1, "R"), (1, "L")):  # 캐릭터 기준 +X가 오른손 쪽
        hx = cx + s * 0.1
        capsule(f"M_Thigh_{side}", (hx, cy, 0.48), (hx, cy + 0.42, 0.48), 0.07, root, g)
        capsule(f"M_Shin_{side}", (hx, cy + 0.42, 0.48), (hx, cy + 0.45, 0.07), 0.055, root, g)
        box(f"M_Foot_{side}", (0.09, 0.22, 0.06), (hx, cy + 0.5, 0.03), parent=root, gray=g)
        sh = (cx + s * 0.2, cy + 0.03, 0.93)
        el = (cx + s * 0.23, cy + 0.27, 0.8)
        wr = (cx + s * 0.13, cy + 0.52, DESK_TOP_Z + 0.04)
        capsule(f"M_UpperArm_{side}", sh, el, 0.05, root, g)
        capsule(f"M_Forearm_{side}", el, wr, 0.043, root, g)
        sphere(f"M_Hand_{side}", 0.045, wr, root, g)
    return root


def build_open_book(name, loc, normal, parent=None):
    """펼친 책. 로컬 +Z가 페이지 면, 표지는 아래(-Z)에 숨음. normal 방향으로 페이지가 향함."""
    root = empty(name, loc, parent)
    root.rotation_euler = Vector(normal).normalized().to_track_quat("Z", "Y").to_euler()
    v = math.radians(8)  # 양쪽 페이지가 V자로 살짝 들림
    for s, side in ((-1, "L"), (1, "R")):
        p = box(f"{name}_Pages{side}", (0.16, 0.23, 0.022), (s * 0.08, 0, 0.012),
                rot=(0, -s * v, 0), parent=root, gray=0.95)
        c = box(f"{name}_Cover{side}", (0.165, 0.24, 0.006), (s * 0.083, 0, -0.004),
                rot=(0, -s * v, 0), parent=root, gray=0.3)
    return root


def make_papers(n=20, parent=None):
    papers = []
    for i in range(n):
        p = plane(f"Paper_{i:02d}", 0.21, 0.297, parent=parent, gray=0.95)
        papers.append(p)
    return papers


def radial_rot(dirv, tilt):
    """종이 면이 원 바깥(방사) 방향을 보도록, 약간 기울임."""
    q = dirv.to_track_quat("Z", "Y")
    e = q.to_euler()
    e.rotate(Euler(tilt))
    return e


# ---------------------------------------------------------------- cuts
def cut1():
    sc = reset_scene(1)
    sc.render.stamp_note_text = "CUT1  35mm  dolly-in 0.4m / 3s"
    build_floor()
    build_desk()
    build_chair()
    build_lamp()
    build_mannequin()

    # 종이 20장: 머리 높이 반지름 0.8m 원 경로, 천천히 회전 (120f 동안 60도)
    rig = empty("PaperRing", HEAD)
    rnd = random.Random(1)
    for i, p in enumerate(make_papers(20, rig)):
        a = 2 * math.pi * i / 20
        dirv = Vector((math.cos(a), math.sin(a), 0))
        # 렌즈(0.95m)를 직접 가리지 않도록 머리 높이~약간 위로 분포
        p.location = dirv * 0.8 + Vector((0, 0, rnd.uniform(0.08, 0.3)))
        p.rotation_euler = radial_rot(dirv, (rnd.uniform(-.25, .25), rnd.uniform(-.25, .25), rnd.uniform(-.6, .6)))
    key(rig, "rotation_euler", 1, (0, 0, 0))
    key(rig, "rotation_euler", FRAMES, (0, 0, RING_SPEED * (FRAMES - 1)))
    set_linear(rig)

    # 카메라: 캐릭터에서 1.2m, 책상(0.75)보다 살짝 높은 1.0m, 3초(72f) 동안 0.4m 달리 인
    aim = Vector((0, CHAR_Y, 1.08))
    cam = camera("Cam_Cut1", 35, (0, CHAR_Y + 1.2, 0.95), aim)
    key(cam, "location", 1)
    key(cam, "location", FRAMES, (0, CHAR_Y + 0.8, 0.95))  # 3초(72f) 전체


def cut2():
    sc = reset_scene(2)
    sc.render.stamp_note_text = "CUT2  50mm  3/4 front-right, orbit 15deg / 3.5s"
    build_floor()
    build_desk()
    build_chair()
    build_lamp()
    build_mannequin()

    # 카메라 리그: 캐릭터 앞쪽 오른편(+X,+Y) 3/4. 3.5초(84f) 동안 15도 오빗.
    pivot = empty("CamPivot", (0, -0.35, 0.95))
    dist, start_az = 2.6, math.radians(40)   # +Y 축에서 +X 쪽으로 40도 → 55도
    cam = camera("Cam_Cut2", 50, (0, 0, 0))
    cam.parent = pivot
    cam.location = (math.sin(start_az) * dist, math.cos(start_az) * dist, 0.35)
    target = empty("CamTarget", (0, -0.3, 0.98))
    con = cam.constraints.new("TRACK_TO")
    con.target = target
    con.track_axis, con.up_axis = "TRACK_NEGATIVE_Z", "UP_Y"
    key(pivot, "rotation_euler", 1, (0, 0, 0))
    key(pivot, "rotation_euler", FRAMES, (0, 0, -math.radians(15)))  # 3.5초(84f) 전체  # 음수 = +X 쪽으로 더 돎

    # 펼친 책: 페이지가 카메라 쪽(오빗 중간 방위)으로 기울어짐, 표지는 바닥에 깔려 안 보임
    mid_az = start_az + math.radians(7.5)
    book_loc = Vector((0.05, -0.12, DESK_TOP_Z + 0.03))
    cam_mid = Vector((0, -0.35, 0.95)) + Vector((math.sin(mid_az) * dist, math.cos(mid_az) * dist, 0.35))
    normal = (Vector((0, 0, 1)) * 1.2 + (cam_mid - book_loc).normalized()).normalized()
    book = build_open_book("Book", book_loc, normal)
    box("Book_Stand", (0.3, 0.2, 0.03), (0.05, -0.12, DESK_TOP_Z + 0.01), gray=0.35)

    # 종이 애니메이션: f1-20 원 회전 → f20-38 일렬 정렬 → 순차적으로 책 안으로 (f40~84)
    rnd = random.Random(2)
    papers = make_papers(20)
    line_y, line_z = -0.1, 1.33
    line_rot = (cam_mid - Vector((0, line_y, line_z))).to_track_quat("Z", "Y").to_euler()
    book_rot = book.rotation_euler.copy()
    omega = RING_SPEED
    phases = [2 * math.pi * i / 20 for i in range(20)]
    # 원에서의 x 좌표 순서대로 일렬 슬롯 배정 (교차 최소화)
    order = sorted(range(20), key=lambda i: math.cos(phases[i] + omega * 20))
    slot = {idx: k for k, idx in enumerate(order)}
    for i, p in enumerate(papers):
        h = rnd.uniform(-0.15, 0.15)
        tilt = (rnd.uniform(-.4, .4), rnd.uniform(-.4, .4), rnd.uniform(-.6, .6))
        for f in list(range(1, 21, 3)) + [20]:   # f1-20 원 회전
            a = phases[i] + omega * f
            dirv = Vector((math.cos(a), math.sin(a), 0))
            key(p, "location", f, HEAD + dirv * 0.8 + Vector((0, 0, h)))
            key(p, "rotation_euler", f, radial_rot(dirv, tilt))
        k = slot[i]
        x = -0.6 + 1.2 * k / 19
        key(p, "location", 38, (x, line_y, line_z))   # f20-38 일렬 정렬
        key(p, "rotation_euler", 38, line_rot)
        start = 40 + round(1.5 * k)   # f40~84 순차적으로 책 안으로
        key(p, "location", start)
        key(p, "scale", start, (1, 1, 1))
        key(p, "location", start + 9, book_loc + Vector((x * 0.3, 0.05, 0.25)))
        key(p, "rotation_euler", start + 9, book_rot)
        key(p, "location", min(start + 16, FRAMES), book_loc + Vector((0, 0, 0.03)))
        key(p, "scale", min(start + 16, FRAMES), (0.05, 0.05, 0.05))


def cut3():
    sc = reset_scene(3)
    sc.render.stamp_note_text = "CUT3  24mm  low angle, group rise Z+6m / 4.5s ease-in"
    build_floor()

    # 상승 그룹: 책상 + 의자 + 캐릭터 + 책 (+스탠드) + 불꽃 원뿔
    grp = empty("RiseGroup", (0, 0, 0))
    build_desk(grp)
    build_chair(grp)
    build_lamp(grp)
    build_mannequin(grp)
    build_open_book("Book", (0.05, -0.12, DESK_TOP_Z + 0.02), (0, 0.15, 1), grp)
    for i, x in enumerate((-0.35, 0.0, 0.35)):
        cylinder(f"Flame_{i}", 0.09, 0.4, (x, 0.0, 0.42), rot=(math.pi, 0, 0),
                 parent=grp, gray=0.98, r2=0.0)   # 꼭짓점이 아래로
    rise_end = FRAMES   # 4.5초(108f) 전체
    key(grp, "location", 1, (0, 0, 0), interp="QUAD", easing="EASE_IN")
    key(grp, "location", rise_end, (0, 0, 6.0))

    # 뒤쪽 벽 + 창문 개구부 (x -0.8~0.8, z 1.2~3.0)
    wy, wg = -1.6, 0.5
    box("Wall_L", (2.2, 0.15, 5), (-1.9, wy, 2.5), gray=wg)
    box("Wall_R", (2.2, 0.15, 5), (1.9, wy, 2.5), gray=wg)
    box("Wall_Bottom", (1.6, 0.15, 1.2), (0, wy, 0.6), gray=wg)
    box("Wall_Top", (1.6, 0.15, 2.0), (0, wy, 4.0), gray=wg)

    # 빛줄기: 창문 중심 뒤에서 방사형으로 뻗는 긴 원기둥
    origin = Vector((0, wy - 0.3, 2.1))
    for i, phi in enumerate(range(-30, 211, 40)):
        ph = math.radians(phi)
        d = Vector((math.cos(ph) * 0.7, 1.0, math.sin(ph) * 0.7)).normalized()
        L = 6.0
        o = cylinder(f"LightBeam_{i}", 0.035, L, origin + d * (L / 2), gray=1.0, seg=12)
        o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()

    # 카메라: 바닥 근처 로앵글, 그룹 상승을 따라 틸트업(살짝 늦게) → 그룹이 화면 위로 빠짐
    cam = camera("Cam_Cut3", 24, (0, 2.6, 0.25))
    look_at(cam, (0, -0.3, 1.0))
    key(cam, "rotation_euler", 1, interp="QUAD", easing="EASE_IN")
    look_at(cam, (0, -0.3, 1.3))   # 그룹보다 덜 틸트 → 마지막에 그룹이 프레임 위로 빠짐
    key(cam, "rotation_euler", rise_end)


def cut4():
    sc = reset_scene(4)
    sc.render.stamp_note_text = "CUT4  35mm locked  clouds in lower third band"
    cam = camera("Cam_Cut4", 35, (0, 0, 0))
    cam.rotation_euler = (math.radians(90), 0, 0)   # +Y를 수평으로 바라봄
    # 화면 세로 정규좌표 v(0=상단,1=하단) → 깊이 d에서의 z
    half_tan = 18.0 / 35.0   # sensor_height/2 / lens

    def z_at(v, d):
        return d * half_tan * (1 - 2 * v)

    def x_half(d):
        return d * half_tan * RES[0] / RES[1]

    # 구름: 하단 1/3 띠 안(v 0.68~0.88)에만. 위 15%, 가운데, 맨 아래 띠는 비움.
    rnd = random.Random(4)
    for i in range(14):
        d = rnd.uniform(9, 14)
        v = rnd.uniform(0.73, 0.83)
        xh = x_half(d)
        w = rnd.uniform(0.35, 0.7) * xh * 2
        hgt = (z_at(0.68, d) - z_at(0.88, d)) * rnd.uniform(0.35, 0.55)

        def b(bm):
            bmesh.ops.create_circle(bm, cap_ends=True, segments=32, radius=0.5)
        c = mesh_obj(f"Cloud_{i:02d}", b, gray=rnd.uniform(0.85, 1.0))
        c.rotation_euler = (math.radians(90), 0, 0)
        c.scale = (w, hgt, 1)
        x0 = rnd.uniform(-xh, xh)
        c.location = (x0, d, z_at(v, d))
        drift = rnd.uniform(0.15, 0.4) * (1 if i % 2 else -1)
        key(c, "location", 1)
        key(c, "location", FRAMES, (x0 + drift, d, z_at(v, d)))
        set_linear(c)


CUTS = {1: cut1, 2: cut2, 3: cut3, 4: cut4}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    cut, outdir = int(argv[0]), os.path.abspath(argv[1])
    render = "--no-render" not in argv
    CUTS[cut]()
    sc = bpy.context.scene
    sc.frame_set(1)
    os.makedirs(outdir, exist_ok=True)
    frames_dir = os.path.join(outdir, f"frames_cut{cut}")
    os.makedirs(frames_dir, exist_ok=True)
    sc.render.image_settings.file_format = "PNG"
    sc.render.filepath = os.path.join(frames_dir, "f_")
    blend = os.path.join(outdir, f"ybm_previs_cut{cut}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print("SAVED", blend)
    if render:
        bpy.ops.render.render(animation=True)
        print("RENDERED", frames_dir)


if __name__ == "__main__":
    main()
