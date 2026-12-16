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


def attach(obj, piv, piv_world):
    """월드 좌표로 만든 오브젝트를 회전 없는 피벗 아래로 옮김 (월드 위치 유지)."""
    obj.parent = piv
    obj.location = Vector(obj.location) - Vector(piv_world)
    return obj


def build_mannequin(parent=None):
    """앉은 마네킹(캡슐 프록시). +Y(책상)를 바라봄.
    피벗 계층: Mannequin > M_Spine(골반) > M_HeadPivot(목), M_Shoulder_*(어깨) > M_Elbow_*(팔꿈치).
    회전 규칙: X+ = 고개 듦/상체 뒤로 젖힘/팔 들어올림, Z+ = 캐릭터 기준 왼쪽(-X)으로 돌림.
    반환: 피벗 dict."""
    root = empty("Mannequin", (0, 0, 0), parent)
    cx, cy = 0.0, CHAR_Y
    g = 0.72
    hip_w = Vector((cx, cy, 0.5))
    spine = empty("M_Spine", hip_w, root)
    rig = {"root": root, "spine": spine}
    capsule("M_Pelvis", (cx - 0.1, cy, 0.5), (cx + 0.1, cy, 0.5), 0.09, root, g)
    attach(capsule("M_Torso", (cx, cy, 0.56), (cx, cy + 0.04, 0.95), 0.13, None, g), spine, hip_w)
    neck_w = Vector((cx, cy + 0.05, 1.0))
    headp = empty("M_HeadPivot", neck_w - hip_w, spine)
    rig["head"] = headp
    attach(capsule("M_Neck", (cx, cy + 0.05, 1.0), (cx, cy + 0.06, 1.07), 0.045, None, g), headp, neck_w)
    attach(sphere("M_Head", 0.1, HEAD, None, g), headp, neck_w)
    # 얼굴 방향 표시(코 프록시): 고개 방향이 읽히도록
    attach(box("M_Nose", (0.03, 0.04, 0.05), HEAD + Vector((0, 0.1, -0.01)), gray=0.5), headp, neck_w)
    for s, side in ((-1, "R"), (1, "L")):
        hx = cx + s * 0.1
        capsule(f"M_Thigh_{side}", (hx, cy, 0.48), (hx, cy + 0.42, 0.48), 0.07, root, g)
        capsule(f"M_Shin_{side}", (hx, cy + 0.42, 0.48), (hx, cy + 0.45, 0.07), 0.055, root, g)
        box(f"M_Foot_{side}", (0.09, 0.22, 0.06), (hx, cy + 0.5, 0.03), parent=root, gray=g)
        sh = Vector((cx + s * 0.2, cy + 0.03, 0.93))
        el = Vector((cx + s * 0.23, cy + 0.27, 0.8))
        wr = Vector((cx + s * 0.13, cy + 0.52, DESK_TOP_Z + 0.04))
        shp = empty(f"M_Shoulder_{side}", sh - hip_w, spine)
        elp = empty(f"M_Elbow_{side}", el - sh, shp)
        rig[f"shoulder_{side}"], rig[f"elbow_{side}"] = shp, elp
        attach(capsule(f"M_UpperArm_{side}", sh, el, 0.05, None, g), shp, sh)
        attach(capsule(f"M_Forearm_{side}", el, wr, 0.043, None, g), elp, el)
        attach(sphere(f"M_Hand_{side}", 0.045, wr, None, g), elp, el)
    return rig


def rot_keys(obj, keys, axis_order="XYZ"):
    """keys: [(frame, (x°, y°, z°)), ...] 도 단위 회전 키."""
    for f, deg in keys:
        key(obj, "rotation_euler", f, tuple(math.radians(d) for d in deg))


def build_open_book(name, loc, normal, parent=None):
    """펼친 책. 로컬 +Z가 페이지 면, 표지는 아래(-Z)에 숨음. normal 방향으로 페이지가 향함.
    각 쪽은 책등(힌지) 피벗에 붙어 있어 넘김/들썩임 애니메이션 가능. 반환: (root, {L,R 힌지})."""
    root = empty(name, loc, parent)
    root.rotation_euler = Vector(normal).normalized().to_track_quat("Z", "Y").to_euler()
    v = math.radians(8)  # 양쪽 페이지가 V자로 살짝 들림
    hinges = {}
    for s, side in ((-1, "L"), (1, "R")):
        h = empty(f"{name}_Hinge{side}", (0, 0, 0), root)
        h.rotation_euler = (0, -s * v, 0)
        box(f"{name}_Pages{side}", (0.16, 0.23, 0.022), (s * 0.08, 0, 0.012), parent=h, gray=0.95)
        box(f"{name}_Cover{side}", (0.165, 0.24, 0.006), (s * 0.083, 0, -0.004), parent=h, gray=0.3)
        hinges[side] = h
    return root, hinges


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


def based_mesh(name, r1, r2, depth, parent=None, gray=0.6, seg=24):
    """밑면이 원점에 있고 +Z로 뻗는 원뿔/원기둥 (원점 기준 길이 스케일용)."""
    def b(bm):
        bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r1, radius2=r2, depth=depth)
        for vtx in bm.verts:
            vtx.co.z += depth / 2
    return mesh_obj(name, b, parent, gray)


def lean_with_hands(rig, frame, spine_x, extra=None):
    """상체를 기울여도 손이 책상에서 뜨지 않게 어깨를 반대로 보정."""
    extra = extra or {}
    rot_keys(rig["spine"], [(frame, (spine_x, 0, 0))])
    for side in ("L", "R"):
        rot_keys(rig[f"shoulder_{side}"], [(frame, (-spine_x + extra.get(side, 0), 0, 0))])


# ---------------------------------------------------------------- cuts
def cut1():
    sc = reset_scene(1)
    sc.render.stamp_note_text = "CUT1  35mm  dolly-in 0.4m / 3s"
    build_floor()
    build_desk()
    build_chair()
    build_lamp()
    rig = build_mannequin()

    # 캐릭터: 고개를 들어 도는 종이를 따라봄 + 미세 호흡
    rot_keys(rig["head"], [(1, (4, 0, -14)), (20, (12, 0, -4)), (44, (18, 0, 8)), (72, (17, 0, 18))])
    for f in range(1, FRAMES + 1, 9):
        lean_with_hands(rig, f, 1.2 * math.sin(2 * math.pi * f / 36))

    # 종이 20장: 머리 높이 반지름 0.8m 원 경로, 천천히 회전 + 장마다 출렁임/흔들림
    ring = empty("PaperRing", HEAD)
    rnd = random.Random(1)
    for i, p in enumerate(make_papers(20, ring)):
        a = 2 * math.pi * i / 20
        dirv = Vector((math.cos(a), math.sin(a), 0))
        # 렌즈(0.95m)를 직접 가리지 않도록 머리 높이~약간 위로 분포
        base = dirv * 0.8 + Vector((0, 0, rnd.uniform(0.08, 0.3)))
        brot = radial_rot(dirv, (rnd.uniform(-.25, .25), rnd.uniform(-.25, .25), rnd.uniform(-.6, .6)))
        ph, amp, wob = rnd.uniform(0, 2 * math.pi), rnd.uniform(0.025, 0.05), rnd.uniform(0.12, 0.25)
        for f in range(1, FRAMES + 1, 6):
            t = 2 * math.pi * f / 40 + ph
            key(p, "location", f, base + Vector((0, 0, amp * math.sin(t))))
            key(p, "rotation_euler", f, Euler((brot.x + wob * math.sin(t * 1.3), brot.y + wob * 0.6 * math.cos(t),
                                                brot.z + wob * math.sin(t * 0.7))))
    key(ring, "rotation_euler", 1, (0, 0, 0))
    key(ring, "rotation_euler", FRAMES, (0, 0, RING_SPEED * (FRAMES - 1)))
    set_linear(ring)

    # 카메라: 캐릭터에서 1.2m, 책상(0.75)보다 살짝 높은 눈높이, 3초(72f) 동안 0.4m 달리 인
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
    rig = build_mannequin()

    # 카메라 리그: 캐릭터 앞쪽 오른편(+X,+Y) 3/4. 3.5초(84f) 동안 15도 오빗.
    pivot = empty("CamPivot", (0, -0.35, 0.95))
    dist, start_az = 2.6, math.radians(40)   # +Y 축에서 +X 쪽으로 40도 → 55도
    cam = camera("Cam_Cut2", 50, (0, 0, 0))
    cam.parent = pivot
    cam.location = (math.sin(start_az) * dist, math.cos(start_az) * dist, 0.35)
    target = empty("CamTarget", (0, -0.3, 1.04))
    con = cam.constraints.new("TRACK_TO")
    con.target = target
    con.track_axis, con.up_axis = "TRACK_NEGATIVE_Z", "UP_Y"
    key(pivot, "rotation_euler", 1, (0, 0, 0))
    key(pivot, "rotation_euler", FRAMES, (0, 0, -math.radians(15)))  # 3.5초(84f) 전체, 음수 = +X 쪽으로 더 돎

    # 펼친 책: 페이지가 카메라 쪽(오빗 중간 방위)으로 기울어짐, 표지는 바닥에 깔려 안 보임
    mid_az = start_az + math.radians(7.5)
    book_loc = Vector((0.05, -0.12, DESK_TOP_Z + 0.03))
    cam_mid = Vector((0, -0.35, 0.95)) + Vector((math.sin(mid_az) * dist, math.cos(mid_az) * dist, 0.35))
    normal = (Vector((0, 0, 1)) * 1.2 + (cam_mid - book_loc).normalized()).normalized()
    book, hinges = build_open_book("Book", book_loc, normal)
    box("Book_Stand", (0.3, 0.2, 0.03), (0.05, -0.12, DESK_TOP_Z + 0.01), gray=0.35)

    # 캐릭터: 원(위) → 일렬(정면 위) → 책(아래)으로 시선 이동, 책 쪽으로 몸을 숙이고 손으로 페이지를 짚음
    rot_keys(rig["head"], [(1, (13, 0, 10)), (14, (15, 0, -12)), (30, (11, 0, 6)),
                           (44, (-8, 0, -4)), (60, (-30, 0, -6)), (FRAMES, (-32, 0, -6))])
    lean_with_hands(rig, 1, 0)
    lean_with_hands(rig, 40, 0)
    lean_with_hands(rig, 50, -4, {"L": 14})        # 왼손을 들어
    lean_with_hands(rig, 62, -8, {"L": 0})         # 페이지를 짚음
    lean_with_hands(rig, FRAMES, -9, {"L": -2})
    rot_keys(rig["elbow_L"], [(40, (0, 0, 0)), (50, (10, 0, 0)), (62, (0, 0, 0))])

    # 종이가 들어올 때마다 오른쪽 페이지가 들썩임 (f44~84, 점점 잦아듦)
    v = math.radians(8)
    flutter = [0, 22, 6, 18, 4, 14, 3, 9, 2, 5, 0]
    for n, extra in enumerate(flutter):
        rot_keys(hinges["R"], [(44 + 4 * n, (0, -math.degrees(v) - extra, 0))])

    # 종이 애니메이션: f1-20 원 회전 → f20-38 일렬 정렬 → 순차적으로 책 안으로 (f40~84)
    rnd = random.Random(2)
    papers = make_papers(20)
    line_y, line_z = -0.15, 1.5   # 머리 위로 지나가게 (얼굴 가림 방지)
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
        ph = rnd.uniform(0, 2 * math.pi)
        for f in list(range(1, 21, 3)) + [20]:   # f1-20 원 회전 (출렁임 포함)
            a = phases[i] + omega * f
            dirv = Vector((math.cos(a), math.sin(a), 0))
            key(p, "location", f, HEAD + dirv * 0.8 + Vector((0, 0, h + 0.03 * math.sin(f / 5 + ph))))
            key(p, "rotation_euler", f, radial_rot(dirv, tilt))
        k = slot[i]
        x = -0.45 + 0.9 * k / 19
        # 일렬로 정렬하며 살짝 오버슈트 후 정착
        key(p, "location", 32, (x, line_y, line_z + 0.05))
        key(p, "location", 38, (x, line_y, line_z))   # f20-38 일렬 정렬
        key(p, "rotation_euler", 38, line_rot)
        key(p, "scale", 20, (1, 1, 1))
        key(p, "scale", 38, (0.7, 0.7, 0.7))      # 일렬일 땐 조금 작게
        start = 40 + round(1.5 * k)   # f40~84 순차적으로 책 안으로
        key(p, "location", start)
        key(p, "rotation_euler", start)
        key(p, "scale", start, (0.7, 0.7, 0.7))
        spin = Euler((book_rot.x, book_rot.y, book_rot.z + math.radians(rnd.choice((-1, 1)) * 90)))
        key(p, "location", start + 9, book_loc + Vector((x * 0.3, 0.05, 0.25)))
        key(p, "rotation_euler", start + 9, spin)
        key(p, "location", min(start + 16, FRAMES), book_loc + Vector((0, 0, 0.03)))
        key(p, "rotation_euler", min(start + 16, FRAMES), book_rot)
        key(p, "scale", min(start + 16, FRAMES), (0.05, 0.05, 0.05))


def cut3():
    sc = reset_scene(3)
    sc.render.stamp_note_text = "CUT3  24mm  low angle, group rise Z+6m / 4.5s ease-in"
    build_floor()
    rnd = random.Random(3)

    # 상승 그룹: RiseGroup(상승) > Shake(예비 동작·진동) > 책상 + 의자 + 캐릭터 + 책 (+스탠드) + 불꽃 원뿔
    grp = empty("RiseGroup", (0, 0, 0))
    shake = empty("RiseShake", (0, 0, 0), grp)
    build_desk(shake)
    build_chair(shake)
    build_lamp(shake)
    rig = build_mannequin(shake)
    build_open_book("Book", (0.05, -0.12, DESK_TOP_Z + 0.02), (0, 0.15, 1), shake)

    lift = 10   # f1-10 덜컹이는 예비 동작, f10부터 상승
    for f, loc in [(1, (0, 0, 0)), (3, (0.012, 0, -0.01)), (5, (-0.015, 0, -0.03)),
                   (7, (0.01, 0, -0.045)), (lift, (0, 0, 0))]:
        key(shake, "location", f, loc)
    for f in range(lift + 3, FRAMES + 1, 3):     # 상승 중 잔진동
        key(shake, "location", f, (rnd.uniform(-.006, .006), rnd.uniform(-.004, .004), rnd.uniform(-.004, .004)))
    key(grp, "location", 1, (0, 0, 0))
    key(grp, "location", lift, (0, 0, 0), interp="QUAD", easing="EASE_IN")
    key(grp, "location", FRAMES, (0, 0, 6.0))      # 4.5초(108f) 안에 Z+6m

    # 불꽃 원뿔 3개: 밑면이 책상 아래에 붙고 꼭짓점이 아래로. 점화 → 깜빡임
    for i, x in enumerate((-0.35, 0.0, 0.35)):
        fl = based_mesh(f"Flame_{i}", 0.09, 0.0, 0.4, parent=shake, gray=0.98)
        fl.location = (x, 0.0, DESK_TOP_Z - 0.04)
        fl.rotation_euler = (math.pi, 0, 0)
        key(fl, "scale", 1, (0.6, 0.6, 0.05))
        key(fl, "scale", 5, (0.9, 0.9, 0.5))
        key(fl, "scale", lift, (1.25, 1.25, 1.5))
        for f in range(lift + 3, FRAMES + 1, 3):
            sz = rnd.uniform(1.0, 1.6)
            sxy = rnd.uniform(0.95, 1.2)
            key(fl, "scale", f, (sxy, sxy, sz))

    # 캐릭터: 덜컹임에 놀라 → 위를 올려다보며 상체를 뒤로
    rot_keys(rig["head"], [(1, (0, 0, 0)), (6, (-6, 0, 0)), (14, (12, 0, 0)), (32, (35, 0, 0)), (FRAMES, (40, 0, 0))])
    lean_with_hands(rig, 1, 0)
    lean_with_hands(rig, 7, -3)
    lean_with_hands(rig, 22, 5)
    lean_with_hands(rig, FRAMES, 6)

    # 뒤쪽 벽 + 창문 개구부 (x -0.8~0.8, z 1.2~3.0)
    wy, wg = -1.6, 0.5
    box("Wall_L", (2.2, 0.15, 5), (-1.9, wy, 2.5), gray=wg)
    box("Wall_R", (2.2, 0.15, 5), (1.9, wy, 2.5), gray=wg)
    box("Wall_Bottom", (1.6, 0.15, 1.2), (0, wy, 0.6), gray=wg)
    box("Wall_Top", (1.6, 0.15, 2.0), (0, wy, 4.0), gray=wg)

    # 빛줄기: 창문 중심 뒤에서 방사형으로 뻗는 긴 원기둥. 뻗어 나오며 천천히 회전, 굵기 펄스
    origin = Vector((0, wy - 0.3, 2.1))
    beams = empty("LightBeamRig", origin)
    key(beams, "rotation_euler", 1, (0, 0, 0))
    key(beams, "rotation_euler", FRAMES, (0, math.radians(25), 0))
    set_linear(beams)
    for i, phi in enumerate(range(-30, 211, 40)):
        ph = math.radians(phi)
        d = Vector((math.cos(ph) * 0.7, 1.0, math.sin(ph) * 0.7)).normalized()
        o = based_mesh(f"LightBeam_{i}", 0.035, 0.035, 6.0, parent=beams, gray=1.0, seg=12)
        o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
        key(o, "scale", 1, (1, 1, 0.15))
        key(o, "scale", 18 + 2 * i, (1, 1, 1.0))
        for n, f in enumerate(range(30 + 3 * i, FRAMES + 1, 14)):
            w = 1.9 if n % 2 == 0 else 1.0
            key(o, "scale", f, (w, w, 1.0))

    # 카메라: 바닥 근처 로앵글, 그룹 상승을 따라 틸트업(살짝 늦게) → 그룹이 화면 위로 빠짐. 상승 진동 셰이크
    cam_shake = empty("CamShake", (0, 2.6, 0.25))
    cam = camera("Cam_Cut3", 24, (0, 2.6, 0.25))
    look_at(cam, (0, -0.3, 1.0))
    cam.parent = cam_shake
    cam.location = (0, 0, 0)
    key(cam, "rotation_euler", 1)
    key(cam, "rotation_euler", lift, interp="QUAD", easing="EASE_IN")
    cam.location = (0, 2.6, 0.25)
    look_at(cam, (0, -0.3, 1.3))   # 그룹보다 덜 틸트 → 마지막에 그룹이 프레임 위로 빠짐
    cam.location = (0, 0, 0)
    key(cam, "rotation_euler", FRAMES)
    key(cam_shake, "rotation_euler", 1, (0, 0, 0))
    for f in (3, 5, 7):
        key(cam_shake, "rotation_euler", f, (math.radians(rnd.uniform(-.5, .5)), 0, math.radians(rnd.uniform(-.4, .4))))
    for f in range(lift, FRAMES + 1, 2):
        a = 0.15 + 0.5 * (f - lift) / (FRAMES - lift)
        key(cam_shake, "rotation_euler", f, (math.radians(rnd.uniform(-a, a)), 0, math.radians(rnd.uniform(-a, a))))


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
    # 모션: 순차적으로 부풀며 살짝 떠오름(f1~36) + 깊이별 속도 차 패럴랙스 드리프트
    rnd = random.Random(4)
    for i in range(14):
        d = rnd.uniform(9, 14)
        v = rnd.uniform(0.74, 0.82)
        xh = x_half(d)
        w = rnd.uniform(0.35, 0.7) * xh * 2
        hgt = (z_at(0.68, d) - z_at(0.88, d)) * rnd.uniform(0.35, 0.5)

        def b(bm):
            bmesh.ops.create_circle(bm, cap_ends=True, segments=32, radius=0.5)
        c = mesh_obj(f"Cloud_{i:02d}", b, gray=rnd.uniform(0.85, 1.0))
        c.rotation_euler = (math.radians(90), 0, 0)
        x0 = rnd.uniform(-xh, xh)
        drift = (5.0 / d) * (1 if i % 2 else -1)        # 가까울수록 빠름
        delay = rnd.randint(0, 14)
        for f in range(1, FRAMES + 1, 4):
            t = min(1.0, max(0.0, (f - 1 - delay) / 24))
            e = 1 - (1 - t) ** 3                         # ease-out
            vz = v + 0.025 * (1 - e)
            x = x0 + drift * (f - 1) / (FRAMES - 1)
            key(c, "location", f, (x, d, z_at(vz, d)))
            s = 0.55 + 0.45 * e
            key(c, "scale", f, (w * s, hgt * s, 1))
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
