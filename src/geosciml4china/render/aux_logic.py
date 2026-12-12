"""断层辅助点归属判别库（2026-09-16 用户规则固化）。

判别链：射线方向 → 距离约束带 → **接近平均距离优先** → 人工裁定兜底。

规则（用户 2026-09-16 定）：判断倾向标识点归属时，与断层的距离纳入考虑；
多条候选断层并存时，以接近该类符号平均距离（特征距离，实测分布中位数）
者优先，替代简单首穿。

特征距离（实测标定）：库尔干 1894≈277m、1281≈115m；英吉沙 1851≈297m、
1281≈131m（同属 1281 图形，两幅实测一致故共用 1281 值时按本幅中位数）。
"""
from __future__ import annotations

# 各符号类型的特征距离（平均锚距，实测分布中位数；跨图幅复用时按本幅标定）
# 注：geosciml4china.render.__init__ 导出链依赖本常量——verif 消费经 profile
# char_dists（剖面通道），本常量仅保 API 兼容（2026-10-02 泛化审计）
CHAR_DIST_DEFAULT: dict[int, float] = {
    1894: 277.0,   # 库尔干 1894 倾向箭头锚距中位（≈1.1mm@1:25万）
    1281: 115.0,   # 库尔干 1281 短刺锚距中位（≈0.46mm）
    1851: 297.0,   # 英吉沙 1851 倾向箭头锚距中位
}



import math
from typing import Any

def ray_hits_all(
    geom: Any,
    angle_deg: float,
    sign: float,
    fgeoms: Any,
    lon_m: float,
    lat_m: float,
    max_ray_m: float = 30000.0,
) -> list[tuple[float, int]]:
    """自子图点沿 ±u 射线求全部命中段。

    返回 [(dist_m, seg_idx), ...] 按距离升序；符号方向约定
    u=(−sinθ, cosθ)（θ 自 y 轴/指北逆时针），sign=-1 反向、+1 正向。
    恒等式（2026-09-23 用户定，双幅）：功能轴 u 的罗盘方位 ≡ (360−θ) mod 360——
    库尔干 b(1894) 地质倾向=360−θ、a(1281) 同；英吉沙 b(1851) θ 自指南
    逆时针，地质倾向=180−θ（θ<180）或 540−θ（θ≥180），英吉沙 a 与
    库尔干同。
    """
    from shapely.geometry import LineString

    th = math.radians(angle_deg)
    ux, uy = -math.sin(th), math.cos(th)
    x0m, y0m = geom.x * lon_m, geom.y * lat_m
    ray = LineString([(x0m, y0m),
                      (x0m + sign * ux * max_ray_m, y0m + sign * uy * max_ray_m)])
    hits: list[tuple[float, int]] = []
    for i, g in enumerate(fgeoms):
        if g is None or g.is_empty:
            continue
        gm = LineString([(c[0] * lon_m, c[1] * lat_m) for c in g.coords])
        inter = ray.intersection(gm)
        if inter.is_empty:
            continue
        cand = [inter] if inter.geom_type == "Point" else \
            [q for q in getattr(inter, "geoms", []) if q.geom_type == "Point"]
        if cand:
            q = min(cand, key=lambda q: (q.x - x0m) ** 2 + (q.y - y0m) ** 2)
            d = math.hypot(q.x - x0m, q.y - y0m)
            if d > 1.0:
                hits.append((d, i))
    hits.sort()
    return hits


def ray_first(hits: list[tuple[float, int]]) -> tuple[float, int] | None:
    """首穿段（默认逻辑）。"""
    return hits[0] if hits else None


def pick_by_char_dist(
    hits: list[tuple[float, int]],
    char_dist: float | None,
) -> tuple[float, int] | None:
    """接近平均距离优先（2026-09-16 用户规则）：
    多条候选断层并存时，以 |dist − char_dist| 最小者为归属。"""
    if not hits:
        return None
    if char_dist is None:
        return hits[0]
    return min(hits, key=lambda h: abs(h[0] - char_dist))


def associate_by_ray(
    geom: Any,
    angle_deg: float,
    sign: float,
    fgeoms: Any,
    lon_m: float,
    lat_m: float,
    char_dist: float | None = None,
) -> tuple[float, int] | None:
    """倾向标识点归属判别一站式接口：
    射线全命中 → 接近平均距离优先（char_dist 为空则首穿）。"""
    return pick_by_char_dist(
        ray_hits_all(geom, angle_deg, sign, fgeoms, lon_m, lat_m), char_dist)


def associate_dual_ray(
    geom: Any,
    angle_deg: float,
    primary_sign: float,
    fgeoms: Any,
    lon_m: float,
    lat_m: float,
    char_dist: float,
    gate: float = 3.0,
    band: float = 2.0,
    b_proximity: dict | None = None,
    seg2fid: dict | None = None,
    b_range_m: float = 4000.0,
) -> tuple[tuple[float, int] | None, str]:
    """距离门控 + b 可用性歧义裁决的双向射线归属（2026-09-22 用户定升级版）。

    源数据符号方向存在个别反置（英吉沙 1281 实测 8/164 远距反置 + ID189/ID188
    平行股诱饵反置）：
    **双方向常检**——主/反向命中均按接近特征距离优先取段：
    - 仅主向在特征门（≤gate×char）内、反向不在特征带（≤band×char）→ 主向正常；
    - 主向超门/无命中、反向落入特征带 → 反置（flipped）；
    - **双向均落特征带 → 歧义**：以 b 可用性裁决（候选段所在实体 b_range_m 内有
      1851/1894 b 点者优先——a 必依附于 b；两侧均无 b → "ambiguous" 交异常册）；
    - 双向均超门 → 主向（超距，调用方判异常）。

    b_proximity: {fault_id: [(bx, by), ...]}（各实体 b 点坐标）；
    seg2fid: {seg_idx: fault_id}。缺省（None）时退化为 2026-09-21 距离门控版。
    返回 ((dist_m, seg_idx) | None, method)；method:
    "ray_back"/"ray_fwd"（主向正常）/ "ray_back_flipped"/"ray_fwd_flipped"
    （反置改向）/ "ambiguous"（双向歧义不可决）/ "unassigned"。
    """
    primary = pick_by_char_dist(
        ray_hits_all(geom, angle_deg, primary_sign, fgeoms, lon_m, lat_m),
        char_dist)
    other = pick_by_char_dist(
        ray_hits_all(geom, angle_deg, -primary_sign, fgeoms, lon_m, lat_m),
        char_dist)
    main_name = "ray_back" if primary_sign < 0 else "ray_fwd"
    p_in = primary is not None and primary[0] <= gate * char_dist
    o_in = other is not None and other[0] <= band * char_dist

    if p_in and not o_in:
        return primary, main_name
    if not p_in and o_in:
        return other, main_name + "_flipped"
    if p_in and o_in:
        # 双向均落特征带 → 歧义：b 可用性裁决（a 必依附于 b）
        if not b_proximity or not seg2fid:
            return primary, main_name  # 缺省退化为 2026-09-21 距离门控版
        def _b_near(seg_i):
            fid = seg2fid.get(seg_i)
            for bx, by in b_proximity.get(fid, []):
                d = ((geom.x - bx) * lon_m) ** 2 + ((geom.y - by) * lat_m) ** 2
                if d <= b_range_m * b_range_m:
                    return True
            return False

        p_b = _b_near(primary[1])
        o_b = _b_near(other[1])
        if o_b and not p_b:
            return other, main_name + "_flipped"
        if p_b:
            return primary, main_name
        return None, "ambiguous"
    return primary, ("unassigned" if primary is None else main_name)


def strike_slip_sense(
    geom: Any,
    a_xy: tuple[float, float],
    b_xy: tuple[float, float],
    lon_m: float,
    lat_m: float,
) -> float:
    """走滑旋向判别（2026-09-25 用户改进算法）。

    走滑断层辅助点 a,b 向断层引垂线，**垂足 c,d 即为与辅助点 a,b 对应的
    断层端点**；钩对矢量 **T=b−a**、端点矢量 **V=d−c**，判别量
    **z=T×V**——**z 正=左行、z 负=右行**。

    优越性（对 2026-09-25 误判案的纠正）：
    - **与链向无关**——T 取钩对矢量（a→b），不含断层走向变量，根除数字化
      方向/链定向造成的 z 符号翻转（seg60/72/274 三组左行一致验证）；
    - **a/b 交换不变**——(−T)×(−V)=T×V，无需指认首/尾端钩；
    - 解决钩对纵向近距（V≈T 弦向）时的判别失效（钩对矢量横跨断层分量
      保证 z 稳定）。

    **物理语义锚（2026-10-16 用户裁定）**：辅助点对的**运动方向=对背离
    方向（非相向）**——z 符号→旋向映射以此为据：对按背离形态绘制（对向
    偏移=运动累积方向），z 直读旋向；**反向偏移的绘图=违反约定形态**
    （矛盾登记对象），不读作相反旋向（合成右行案实测：背离形 z<0=右行
    ✓；反偏移形符号翻转）。

    geom: 断层线几何（LineString）；a_xy/b_xy: 两个走滑钩辅助点坐标 (lon,lat)。
    返回: z（米²）；正=左行、负=右行，|z| 为判别强度。
    """
    from shapely.geometry import Point

    c = geom.interpolate(geom.project(Point(*a_xy)))
    d = geom.interpolate(geom.project(Point(*b_xy)))
    tx = (b_xy[0] - a_xy[0]) * lon_m
    ty = (b_xy[1] - a_xy[1]) * lat_m
    vx = (d.x - c.x) * lon_m
    vy = (d.y - c.y) * lat_m
    return tx * vy - ty * vx


def strike_slip_hook_geometry(
    geom: Any,
    p_xy: tuple[float, float],
    q_xy: tuple[float, float],
    lon_m: float,
    lat_m: float,
    tan_win_m: float = 50.0,
) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """走滑钩线几何（2026-09-25 用户定渲染规格；方向经用户指正定版）。

    自走滑辅助点 p 向断层引垂线，**垂足 c 为与 p 对应的断层端点**；
    钩线自 p 引出，**平行于垂足 c 处的断层走向**（局部切向，弧长窗
    ±tan_win_m），**指向 d→c 方向（记号 d>c，即背向对侧钩垂足 d）**；
    对侧钩同理指向 c→d——**一对钩线背向而指**（初版误实现为对冲，
    用户 2026-09-25 指正）；钩子（端部折刺）**背向断层**——返回的
    away 向量供调用方选取折刺侧。

    geom: 断层线几何（LineString，度制）；p_xy/q_xy: 本钩/对钩坐标
    (lon,lat)。返回 ((dir_mx,dir_my),(away_mx,away_my))：米制单位向量——
    钩线方向（已取向 d→c、背向 d）与背断层方向（垂足→p）；绘制度制
    偏移须 /lon_m /lat_m。垂足近重合（<1m，方向不定）或几何退化返回
    None（调用方退回旧画法）。
    """
    from shapely.geometry import LineString, Point

    if geom is None or geom.is_empty:
        return None
    gm = LineString([(cx * lon_m, cy * lat_m) for cx, cy in geom.coords])
    pm = Point(p_xy[0] * lon_m, p_xy[1] * lat_m)
    qm = Point(q_xy[0] * lon_m, q_xy[1] * lat_m)
    c = gm.interpolate(gm.project(pm))
    d = gm.interpolate(gm.project(qm))
    vdx, vdy = d.x - c.x, d.y - c.y
    if math.hypot(vdx, vdy) < 1.0:
        return None  # 垂足近重合：指向不定
    s_c = gm.project(pm)
    s1 = max(0.0, s_c - tan_win_m)
    s2 = min(gm.length, s_c + tan_win_m)
    if s2 - s1 < 1e-6:
        return None
    p1 = gm.interpolate(s1)
    p2 = gm.interpolate(s2)
    tx, ty = p2.x - p1.x, p2.y - p1.y
    tn = math.hypot(tx, ty)
    if tn < 1e-9:
        return None
    tx, ty = tx / tn, ty / tn
    if tx * vdx + ty * vdy > 0:
        tx, ty = -tx, -ty  # 取向 d→c（背向对侧垂足 d；一对钩线背向而指）
    awx, awy = pm.x - c.x, pm.y - c.y  # 垂足→点 = 背断层方向
    an = math.hypot(awx, awy)
    if an < 1e-9:
        return None
    return (tx, ty), (awx / an, awy / an)


def pair_strike_slip_hooks(
    geom: Any,
    hooks: list,
    lon_m: float,
    lat_m: float,
    tan_win_m: float = 50.0,
) -> dict:
    """走滑钩对配对（2026-09-25 用户定渲染规格配套）。

    同段 238/239 钩按**垂足分居断层两侧 + 弧长最近**成对：每钩计算垂足
    弧长 s 与侧别（切向×(点−垂足) 符号），沿弧长贪心配对异侧最近钩；
    无配对者不入字典（调用方退回旧画法）。

    hooks: [(aux_idx, lon, lat), ...]（同一段断层上的钩点）。
    返回 {aux_idx: partner_aux_idx}（双向）。
    """
    from shapely.geometry import LineString, Point

    if geom is None or geom.is_empty or len(hooks) < 2:
        return {}
    gm = LineString([(cx * lon_m, cy * lat_m) for cx, cy in geom.coords])
    info = []
    for hid, x, y in hooks:
        pm = Point(x * lon_m, y * lat_m)
        s = gm.project(pm)
        f = gm.interpolate(s)
        s1 = max(0.0, s - tan_win_m)
        s2 = min(gm.length, s + tan_win_m)
        p1 = gm.interpolate(s1)
        p2 = gm.interpolate(s2)
        tx, ty = p2.x - p1.x, p2.y - p1.y
        side = tx * (pm.y - f.y) - ty * (pm.x - f.x)
        info.append((s, side, hid))
    info.sort()
    pairs: dict[int, int] = {}
    used: set[int] = set()
    for s, side, hid in info:
        if hid in used:
            continue
        best = None
        for s2, side2, hid2 in info:
            if hid2 in used or hid2 == hid or side2 * side >= 0:
                continue
            d_ = abs(s2 - s)
            if best is None or d_ < best[0]:
                best = (d_, hid2)
        if best is not None:
            pairs[hid] = best[1]
            pairs[best[1]] = hid
            used.add(hid)
            used.add(best[1])
    return pairs


def perp_dist_all(
    geom: Any,
    fgeoms: Any,
    lon_m: float,
    lat_m: float,
) -> list[tuple[float, int]]:
    """点到全部线段的垂直距离（米空间），返回 [(dist_m, seg_idx), ...] 升序。"""
    from shapely.geometry import LineString, Point

    p = Point(geom.x * lon_m, geom.y * lat_m)
    out: list[tuple[float, int]] = []
    for i, g in enumerate(fgeoms):
        if g is None or g.is_empty:
            continue
        gm = LineString([(c[0] * lon_m, c[1] * lat_m) for c in g.coords])
        out.append((p.distance(gm), i))
    out.sort()
    return out


def calibrate_angle_semantics(
    entries: list,
    fgeoms: Any,
    lon_m: float,
    lat_m: float,
    tol_deg: float = 30.0,
    b_sub_nos: tuple = (1851, 1894),
    b_dip_offset_deg: float = 0.0,
) -> tuple[list, dict]:
    """归属后角度语义标定 + 断层倾向计算（2026-09-22 用户定优化；
    真值层级 2026-09-23 用户裁定）。

    **基于旋转角的标定地质语义才是倾向真值；垂足→点方位不能作为真值**——
    - dip_az（**倾向真值**，仅 b 类）：**基于 SLIB 子图初始方向与 MapGIS 逆时针旋转角计算**：
      `dip_az = (slib_initial_azimuth − θ) % 360`，其中 `slib_initial_azimuth` 为 SLIB 子图初始方向
      （如子图1851的初始方向为正南 180°），θ 为 MapGIS 逆时针旋转角。
      库尔干 b(1894) 初始方向为正北 0°；英吉沙 b(1851) 初始方向为正南 180°；
      a(1281) 无倾角语义（None）；
    - place_az（**摆放几何证据**）：垂足→点罗盘方位——符号摆放位置，
      仅用于归属判别、结构组合（a-b-a/a-b 侧别）与摆放偏差核验；
    - sem_type / place_dev：摆放方位相对功能轴 u（方位 360−θ）的符合型
      （0° 型=摆放于 u 侧，库尔干约定 / 180° 型=摆放于 −u 侧，英吉沙 b
      约定、a 反置录入点）与偏离度；place_dev > tol_deg → anomaly=True
      （摆放异常，调用方入异常册）。
    每符号类汇总 dominant_type（图幅约定实测）：库尔干 1894=0° 型、
    英吉沙 1851=180° 型（两幅逐点实证 P90 ≤12°、无 >30° 摆放异常）。

    entries: [{"aux_idx","x","y","angle","seg_idx","sub_no"}]
    返回 (records, summary)：records 逐点 {aux_idx, sub_no, seg_idx, dip_az,
    place_az, u_az, sem_diff, sem_type, place_dev, anomaly}；summary 按
    sub_no 给 {dominant_type, n, n_type0, n_type180}。
    """
    import math
    from shapely.geometry import LineString, Point

    recs = []
    for e in entries:
        g = fgeoms[int(e["seg_idx"])]
        gm = LineString([(c[0] * lon_m, c[1] * lat_m) for c in g.coords])
        p = Point(e["x"] * lon_m, e["y"] * lat_m)
        foot = gm.interpolate(gm.project(p))
        th = float(e["angle"])
        u_az = (360.0 - th) % 360.0                     # 功能轴罗盘方位（真值通道）
        # 倾向真值：基于 SLIB 子图初始方向与 MapGIS 逆时针旋转角计算
        # slib_initial_azimuth：子图初始方向（如子图1851为正南 180°，1894为正北 0°）
        slib_initial_azimuth = 180.0 if e["sub_no"] == 1851 else 0.0
        dip_az = ((slib_initial_azimuth - th) % 360.0
                  if e["sub_no"] in b_sub_nos else None)  # 倾向真值=SLIB初始方向−逆时针旋转角
        place_math = math.degrees(math.atan2(p.y - foot.y, p.x - foot.x)) % 360.0
        place_az = (90.0 - place_math) % 360.0          # 摆放方位（几何证据）
        d = abs(place_az - u_az) % 360.0
        sem_diff = min(d, 360.0 - d)
        sem_type = 180 if sem_diff > 90.0 else 0
        place_dev = (180.0 - sem_diff) if sem_type == 180 else sem_diff
        recs.append({"aux_idx": e["aux_idx"], "sub_no": e["sub_no"],
                     "seg_idx": e["seg_idx"],
                     "dip_az": round(dip_az, 1) if dip_az is not None else None,
                     "place_az": round(place_az, 1),
                     "u_az": round(u_az, 1),
                     "sem_diff": round(sem_diff, 1), "sem_type": sem_type,
                     "place_dev": round(place_dev, 1),
                     "anomaly": bool(place_dev > tol_deg)})
    summary: dict[int, dict] = {}
    for sn in {r["sub_no"] for r in recs}:
        sub = [r for r in recs if r["sub_no"] == sn]
        meds = sorted(r["sem_diff"] for r in sub)
        summary[sn] = {"dominant_type": 180 if meds[len(meds) // 2] > 90 else 0,
                       "n": len(sub),
                       "n_type0": sum(1 for r in sub if r["sem_type"] == 0),
                       "n_type180": sum(1 for r in sub if r["sem_type"] == 180)}
    return recs, summary


def positional_confidence(
    geom: Any,
    seg_idx: int,
    fgeoms: Any,
    lon_m: float,
    lat_m: float,
    char: float,
    lo: float = 0.5,
    hi: float = 2.0,
    gap_frac: float = 0.20,
) -> str:
    """归属置信度判别（2026-09-22 用户定，a/b 通用；2026-09-26 泛化约定）。

    **点与两条断层的垂直距离同在允许距离带（[lo,hi]×char）内、且两者相对
    特征距离的偏差分差 < gap_frac×char（20%）→ "low"**：位置证据不足以
    区分两条断层，归属置信度降级（不剔除、不改判，交结构证据与人工抽检）；
    否则 "high"。归属段自身不在带内时由射线意图裁定（见
    distance_ray_competition），位置置信不降级。
    （泛化约定：分差阈值由绝对 30m 改为相对 20%×特征距离——随各幅特征
    距离自动缩放，跨幅/跨符号类（b≈277–297m、a≈115–131m）自适应。）
    """
    dists = perp_dist_all(geom, fgeoms, lon_m, lat_m)
    d_own = next((d for d, s in dists if s == seg_idx), None)
    if d_own is None or not (lo * char <= d_own <= hi * char):
        return "high"
    gap = gap_frac * char
    for d, s in dists:
        if s == seg_idx or not (lo * char <= d <= hi * char):
            continue
        if abs(abs(d - char) - abs(d_own - char)) < gap:
            return "low"
    return "high"


def distance_ray_competition(
    geom: Any,
    seg_ray: int,
    fgeoms: Any,
    lon_m: float,
    lat_m: float,
    char: float,
    lo: float = 0.5,
    hi: float = 2.0,
    tie_gap_m: float | None = None,
) -> dict | None:
    """距离-射线竞争检核（2026-09-22 用户定优化）。

    垂直距离带 [lo,hi]×char 内 |d−char| 最优段与射线归属段不一致 →
    竞争案例（编图意图沿功能轴，垂直距离只是几何近似；平行股可借垂线
    混入带内——英吉沙 ID201 垂直最优 seg178 为诱饵、射线归属 seg169
    经用户裁定正确案）。竞争案例**维持射线归属**，登记交人工抽检，
    不自动改判。
    tie_gap_m 给定时：归属段虽为带内最优，但与次候选 |d−char| 分差
    < tie_gap_m → 近并列（near_tie）同样登记（结构裁决/人工抽检对象）。
    返回 {"kind": "competition"/"near_tie", ...}，一致且非近并列返回 None。
    """
    dists = perp_dist_all(geom, fgeoms, lon_m, lat_m)
    in_band = [(d, s) for d, s in dists if lo * char <= d <= hi * char]
    if not in_band:
        return None
    in_band.sort(key=lambda t: abs(t[0] - char))
    d_best, s_best = in_band[0]
    d_ray = next((d for d, s in dists if s == seg_ray), None)
    if s_best != seg_ray:
        return {"kind": "competition", "seg_perp": s_best,
                "dist_perp_m": round(d_best, 1),
                "perp_rayseg_m": round(d_ray, 1) if d_ray is not None else None}
    if tie_gap_m is not None and len(in_band) > 1:
        d2, s2 = in_band[1]
        if abs(abs(d2 - char) - abs(d_best - char)) < tie_gap_m:
            return {"kind": "near_tie", "seg_perp": s2,
                    "dist_perp_m": round(d2, 1),
                    "perp_rayseg_m": round(d_best, 1)}
    return None


def discriminate_entity_attitude(
    seq: list,
    arm_m: float = 4000.0,
    pen_a: float = 5000.0,
) -> tuple[list, list, list]:
    """单断层实体产状判别（2026-09-22 用户规则，通用解析逻辑）。

    **优先级：a-b-a 约束优先，无法满足时才用 a-b 规则**——
    ① DP 穷尽 a-b-a 三元组（a=1281 上盘运动指示、b=1851 倾向指示；
       两 a 同侧硬约束、区间 DP 紧凑、臂长 ≤arm_m）；
    ② 未能入三元组的 a 走 a-b 规则兜底：a 必依附于 b 存在，依附同实体
       弧长最近 b（≤arm_m）构成产状语义（a-b 单证）；
    ③ 无 b 可依附的 a 返回 anomaly_idx（调用方登记异常册）。
    判别式统一：a、b 在断层同一侧 = 正断层产状点，否则 = 逆断层产状点。

    **空间最紧凑原则（2026-09-23 用户定，两模式共守）**：a-b-a 与 a-b
    都须满足空间最紧凑——DP 目标函数 Σ跨距 + Σ跳过罚 的全局最小即
    a-b-a 的最紧凑划分（跳过一个 a 罚 PEN_A=5000m ≈ 5km 跨距，宁可让
    a 落 a-b 兜底也不取松散三元组）；a-b 兜底取同实体弧长最近 b，即
    该 a 的最紧凑依附。调用方应逐例复核 a-b 最近性（违规即数据/逻辑
    异常）。

    seq: 该实体上按弧长升序的辅助点 [{"aux_idx","sub_no","s","side"}, ...]，
         sub_no: 1281=a、1851=b；side: ±1。
    返回 (records, anomaly_idx, verdicts)：
      records = [{"form": "a-b-a"/"a-b", "a1281", "b1851", "sides_a",
                  "side_b", "span_m", "verdict"}]
      anomaly_idx = 无 b 可依附的 a 点 aux_idx 列表
      verdicts = 本实体全部判别（与 records 同序）
    """
    import functools

    n = len(seq)

    def inner_cost(x, y):
        return sum(pen_a if seq[t]["sub_no"] == 1281 else 0.0
                   for t in range(x, y))

    @functools.lru_cache(maxsize=None)
    def dp(i):
        if i >= n:
            return 0.0, ()
        r = seq[i]
        if r["sub_no"] == 1851:
            return dp(i + 1)
        c1, p1 = dp(i + 1)
        best = (c1 + pen_a, p1)
        for j in range(i + 1, n):
            if seq[j]["sub_no"] != 1851:
                continue
            if seq[j]["s"] - r["s"] > arm_m:
                break
            for k in range(j + 1, n):
                if seq[k]["sub_no"] != 1281:
                    continue
                span = seq[k]["s"] - r["s"]
                if seq[k]["s"] - seq[j]["s"] > arm_m:
                    break
                if seq[k]["side"] != r["side"]:
                    continue
                c2, p2 = dp(k + 1)
                cand = (span + inner_cost(i + 1, j)
                        + inner_cost(j + 1, k) + c2, p2)
                if cand[0] < best[0]:
                    best = (cand[0], p2 + ((i, j, k),))
        return best

    _, plan = dp(0)
    records = []
    verdicts = []
    used_a = set()
    for i, j, k in plan:
        a1, b_, a2 = seq[i], seq[j], seq[k]
        used_a.update((i, k))
        v = "逆断层产状点" if a1["side"] != b_["side"] else "正断层产状点"
        verdicts.append(v)
        records.append({
            "form": "a-b-a",
            "a1281": f"{a1['aux_idx']}/{a2['aux_idx']}",
            "b1851": b_["aux_idx"],
            "sides_a": f"{a1['side']}/{a2['side']}", "side_b": b_["side"],
            "span_m": round(seq[k]["s"] - seq[i]["s"]), "verdict": v,
        })
    anomaly_idx = []
    for x, r in enumerate(seq):
        if r["sub_no"] != 1281 or x in used_a:
            continue
        best_b = None
        for y, b_ in enumerate(seq):
            if b_["sub_no"] != 1851:
                continue
            d = abs(b_["s"] - r["s"])
            if d > arm_m:
                continue
            if best_b is None or d < best_b[0]:
                best_b = (d, y, b_)
        if best_b is None:
            anomaly_idx.append(r["aux_idx"])
            continue
        b_ = best_b[2]
        v = "逆断层产状点" if r["side"] != b_["side"] else "正断层产状点"
        verdicts.append(v)
        records.append({
            "form": "a-b", "a1281": str(r["aux_idx"]),
            "b1851": b_["aux_idx"],
            "sides_a": str(r["side"]), "side_b": b_["side"],
            "span_m": round(best_b[0]), "verdict": v,
        })
    return records, anomaly_idx, verdicts


def pair_dip_annotations(
    number_rows: list,
    b_points: dict,
    lon_m: float,
    lat_m: float,
    locked: dict | None = None,
    gzece_of_seg: dict | None = None,
    max_pair_m: float = 2000.0,
    value_tol: float = 2.0,
) -> list:
    """断层倾角注释点配对（通用地质语义解析逻辑）。

    **规范化约束（2026-09-26 用户定）**：倾角注释点**依附于**倾向指示点
    （b），遵循**空间最邻近匹配原则**，倾向指示点**最多只能匹配一个**
    倾角注释点（1:1）——注释点与隶属的 b 构成「倾向-倾角」地质语义对
    （b 给倾向、注释给倾角）；归属 = 空间最近的 b 所在断层段，与注释点
    到其他断层线的垂直距离无关（英吉沙 #398 距 seg246 仅 195m 仍归
    b111/seg219 案）。

    共享 b 冲突消解：初配后检测；GZECE 值匹配（单值取绝对差，区间取到
    [dip,dip_hi] 的距离且不使用均值；≤value_tol）为佐证证据，**空间最近者留**
    （原则）；被挤者转配最近**可用** b（≤max_pair_m），无可用者标 anomaly=True
    （调用方入异常册待裁定）。
    **距离硬约束（2026-09-26 用户定）**：b 与倾角注释点超过 max_pair_m
    一律不配对（anomaly）；**b 无可匹配断层时，b 连同其配套注释点一并
    归为编图错误**（调用方登记）；**孤立 a（无 b 依附）不合法，属编图
    错误**（discriminate_entity_attitude anomaly_idx 路径）。
    库尔干 pairs 表 2026-09-26 已按本规范化消解（3 例共享 b：b1778 删
    1701 误配留 1754、b1867 留 1869、b1904 留 1905；1870→b1868/1901→b1900
    转配恰中 GZECE 65°/55° 值匹配）。
    locked（裁定对）先行锁定，不参与冲突裁决。

    number_rows: [{"aux_idx", "x", "y", "dip", optional "dip_hi",
                   "dip_raw", "dip_kind"}, ...]（0 号注释点；dip_hi 为区间上限）
    b_points:    {aux_idx: (x, y, seg_idx)}（已归属的 1851/1894 b 点）
    locked:      {aux_idx: b_aux_idx} 用户裁定对（不改判）
    gzece_of_seg: {seg_idx: GZECE 值}（值匹配证据，缺省不做值裁决）
    返回: [{"aux_idx", "seg_idx", "dist_m", "paired_b", "method", "anomaly"}]
      method: adjudicated_pair / paired_1851 / paired_reassigned / no_b_available
    """
    import math as _m

    def _dist(x1, y1, x2, y2):
        return _m.hypot((x1 - x2) * lon_m, (y1 - y2) * lat_m)

    def _measurement_fields(row):
        return {"dip": row.get("dip"), "dip_hi": row.get("dip_hi"),
                "dip_raw": row.get("dip_raw", ""),
                "dip_kind": row.get("dip_kind", "")}

    b_avail = {bi: (bx, by, sg) for bi, (bx, by, sg) in b_points.items()
               if sg is not None}
    out = []
    used_b = set()
    locked = locked or {}

    # ① 裁定对锁定
    for r in number_rows:
        ai = r["aux_idx"]
        if ai in locked and locked[ai] in b_avail:
            bx, by, sg = b_avail[locked[ai]]
            used_b.add(locked[ai])
            out.append({"aux_idx": ai, "seg_idx": sg,
                        "dist_m": round(_dist(r["x"], r["y"], bx, by), 1),
                        "paired_b": locked[ai],
                        "method": "adjudicated_pair", "anomaly": False,
                        **_measurement_fields(r)})

    # ② 最近 b 初配（未裁定者）；**距离硬约束（2026-09-26 用户定）**：
    # b 与倾角注释点超过 max_pair_m 不配对（标 anomaly，调用方入册）
    pending = []
    for r in number_rows:
        ai = r["aux_idx"]
        if ai in locked:
            continue
        best = None
        for bi, (bx, by, sg) in b_avail.items():
            d = _dist(r["x"], r["y"], bx, by)
            if best is None or d < best[0]:
                best = (d, bi, sg)
        if best is None or best[0] > max_pair_m:
            out.append({"aux_idx": ai, "seg_idx": None, "dist_m": None,
                        "paired_b": None, "method": "no_b_available",
                        "anomaly": True, **_measurement_fields(r)})
            continue
        pending.append({"aux_idx": ai, "x": r["x"], "y": r["y"],
                        **_measurement_fields(r),
                        "dist_m": best[0] if best else None,
                        "paired_b": best[1] if best else None,
                        "seg_idx": best[2] if best else None})

    # ③ 1:1 冲突裁决
    by_b = {}
    for p in pending:
        by_b.setdefault(p["paired_b"], []).append(p)

    def _vmatch(p, bi):
        if gzece_of_seg is None or bi is None:
            return False
        sg = b_avail.get(bi, (None, None, None))[2]
        gz = (gzece_of_seg or {}).get(sg)
        try:
            if gz is None:
                return False
            lower = float(p["dip"])
            upper = p.get("dip_hi")
            target = float(gz)
            if upper is not None:
                upper = float(upper)
                delta = (0.0 if lower <= target <= upper else
                         min(abs(target - lower), abs(target - upper)))
            else:
                delta = abs(lower - target)
            return delta <= value_tol
        except (TypeError, ValueError):
            return False

    for bi, group in by_b.items():
        if bi is None or len(group) <= 1:
            continue
        winners = [p for p in group if _vmatch(p, bi)]
        if len(winners) == 1:
            keep = winners[0]
        else:
            keep = min(group, key=lambda p: p["dist_m"] or 1e18)
        for p in group:
            if p is keep:
                continue
            # 被挤者转配最近可用 b
            alt = None
            for bi2, (bx, by, sg) in b_avail.items():
                if bi2 in used_b or bi2 == bi:
                    continue
                d = _dist(p["x"], p["y"], bx, by)
                if alt is None or d < alt[0]:
                    alt = (d, bi2, sg)
            if alt is not None and alt[0] <= max_pair_m:
                p.update({"paired_b": alt[1], "seg_idx": alt[2],
                          "dist_m": round(alt[0], 1),
                          "method": "paired_reassigned"})
                used_b.add(alt[1])
            else:
                p.update({"paired_b": None, "seg_idx": None,
                          "method": "no_b_available", "anomaly": True})
        used_b.add(bi)

    for p in pending:
        out.append({"aux_idx": p["aux_idx"], "seg_idx": p["seg_idx"],
                    "dist_m": round(p["dist_m"], 1) if p["dist_m"] is not None else None,
                    "paired_b": p["paired_b"],
                    "method": p.get("method", "paired_1851"),
                    "anomaly": p.get("anomaly", False),
                    **_measurement_fields(p)})
    return out


def check_pair_orthogonality(
    fgeoms: Any,
    wt_geoms: Any,
    assoc: Any,
    lon_m: float,
    lat_m: float,
    tol_deg: float = 0.5,
    sub_no: int = 1281,
) -> tuple[float, list]:
    """双短线-断层图面正交不变量校验（2026-09-21 用户定）。

    **断层上盘运动方向指示双短线与所属断层垂直，是可视化视觉必须满足的
    要求，与坐标系无关**——按渲染路径（render_fault_aux_layer 的 1281 分支）
    逐点复算锚点 Q（射线→足点）与实际落段切向（投影定位），核验绘制方向
    （显示空间法线）与断层的图面夹角 = 90°。

    返回 (最大偏差°, 违规清单[(aux_idx, seg_idx, 夹角)])；max_dev ≤ tol_deg 为通过。
    """
    import math
    import numpy as np
    from shapely.geometry import LineString as _LS, Point as _Pt

    def _ray_hit(coords, x0m, y0m, ux_m, uy_m, sgn):
        seg_m = _LS([(c[0] * lon_m, c[1] * lat_m) for c in coords])
        ray = _LS([(x0m, y0m),
                   (x0m + sgn * ux_m * 2000.0, y0m + sgn * uy_m * 2000.0)])
        inter = ray.intersection(seg_m)
        if inter.is_empty:
            return None
        cand = [inter] if inter.geom_type == "Point" else \
            [g for g in getattr(inter, "geoms", []) if g.geom_type == "Point"]
        return min(cand, key=lambda q: (q.x - x0m) ** 2 + (q.y - y0m) ** 2) if cand else None

    max_dev = 0.0
    offenders = []
    for _, a in assoc[assoc["sub_no"] == sub_no].iterrows():
        i = int(a["aux_idx"])
        s = a["seg_idx"]
        if s != s or s is None:
            continue
        geom = wt_geoms[i]
        line = fgeoms[int(s)]
        if geom is None or line is None or line.is_empty:
            continue
        coords = list(line.coords)
        th = math.radians(float(a["angle"]))
        ux_m, uy_m = -math.sin(th), math.cos(th)
        x0m, y0m = geom.x * lon_m, geom.y * lat_m
        qm = _ray_hit(coords, x0m, y0m, ux_m, uy_m, -1.0) or \
            _ray_hit(coords, x0m, y0m, ux_m, uy_m, 1.0)
        if qm is not None:
            qx, qy = qm.x / lon_m, qm.y / lat_m
        else:
            foot = line.interpolate(line.project(geom))
            qx, qy = foot.x, foot.y
        # 切向取 Q 实际落段（投影定位）
        s_len = line.project(_Pt(qx, qy))
        c = np.array(coords, dtype=float)
        cum = np.concatenate([[0], np.cumsum(
            np.sqrt((np.diff(c, axis=0) ** 2).sum(axis=1)))])
        k = max(0, min(int(np.searchsorted(cum, s_len)) - 1, len(coords) - 2))
        dx = coords[k + 1][0] - coords[k][0]
        dy = coords[k + 1][1] - coords[k][1]
        # 绘制方向 = 显示空间法线 (-dy, dx)（度制等比图面）
        lx, ly = -dy, dx
        cosang = abs(lx * dx + ly * dy) / (
            math.hypot(lx, ly) * math.hypot(dx, dy) + 1e-12)
        ang = math.degrees(math.acos(min(1.0, cosang)))
        dev = abs(90.0 - ang)
        max_dev = max(max_dev, dev)
        if dev > tol_deg:
            offenders.append((i, int(s), round(ang, 2)))
    return max_dev, offenders




def chain_arc_position(geom: Any, x: float, y: float, lon_m: float,
                       lat_m: float) -> tuple:
    """点 → 链（米制）弧位与垂直距（MultiLineString 按已排序 part 处理）。"""
    from shapely.geometry import Point as _Pt3
    p = _Pt3(x, y)
    parts = list(geom.geoms) if geom.geom_type == "MultiLineString" else [geom]
    plens = []
    for gp in parts:
        cs = list(gp.coords)
        plens.append(sum(math.hypot((cs[i + 1][0] - cs[i][0]) * lon_m,
                                    (cs[i + 1][1] - cs[i][1]) * lat_m)
                         for i in range(len(cs) - 1)))
    base = [0.0]
    for L in plens:
        base.append(base[-1] + L)
    k = min(range(len(parts)), key=lambda i: parts[i].distance(p))
    gp = parts[k]
    s = gp.project(p)
    foot = gp.interpolate(s)
    arc = base[k] + ((s / gp.length) * plens[k] if gp.length else 0.0)
    dperp = math.hypot((foot.x - x) * lon_m, (foot.y - y) * lat_m)
    return arc, dperp


def identify_strike_slip_hooks(geom: Any, aux_pool: list, lon_m: float,
                               lat_m: float, *,
                               band: tuple = (50.0, 500.0),
                               max_foot_sep: float = 7000.0,
                               min_side_m: float = 10.0) -> list:
    """走滑钩对空间识别（2026-10-01 用户裁定「标定算法根据空间知识识别
    走滑断层辅助点」）——不依赖符号码表：候选池（未被 a/b/注释角色消费
    的断层辅助点）内按空间签名配对：

    ① 距断层垂直距在带 [50,500]m（太近=线上符号、太远=非本段辅助点）；
    ② 成对分居两侧（异侧，侧别垂直分量 ≥min_side_m）；
    ③ 垂足纵向间距 ≤max_foot_sep（钩对垂足=滑移段端点、间距=滑移段长；
    四幅实测 598–6483m→7km 界（奥 F002 第二对 6483m 收全），与臂隙 5km 裁定同量级）；
    ④ 旋向由 strike_slip_sense 直算（交换不变，无需配对函数）。

    geom: 断层线（度制）；aux_pool: [(id, x, y), ...]（度制坐标）。
    返回 [dict(pair=(a_xy, b_xy), ids=(ida, idb), z=…, sense=左行/右行,
    dist_m=(da, db), foot_sep_m=…)]。
    """
    from shapely.geometry import Point as _Pt2

    parts = list(geom.geoms) if geom.geom_type == "MultiLineString" else [geom]
    pts = []
    for pid, x, y in aux_pool:
        p = _Pt2(x, y)
        k = min(range(len(parts)), key=lambda i: parts[i].distance(p))
        _gp = parts[k]
        s = _gp.project(p)
        foot = _gp.interpolate(s)
        dperp = math.hypot((foot.x - x) * lon_m, (foot.y - y) * lat_m)
        if not (band[0] <= dperp <= band[1]):
            continue
        arc_m, _ = chain_arc_position(geom, x, y, lon_m, lat_m)
        e = 1e-9
        p1 = _gp.interpolate(min(_gp.length, s + e))
        p2 = _gp.interpolate(max(0.0, s - e))
        tx = (p1.x - p2.x) * lon_m
        ty = (p1.y - p2.y) * lat_m
        px = (x - foot.x) * lon_m
        py = (y - foot.y) * lat_m
        cross = tx * py - ty * px
        tlen = math.hypot(tx, ty) or 1e-9
        if abs(cross) / tlen < min_side_m:
            continue  # 近线侧别不可判
        pts.append((pid, x, y, dperp, arc_m, 1 if cross > 0 else -1))
    pairs = []
    used = set()
    for i in range(len(pts)):
        if pts[i][0] in used:
            continue
        best = None
        for j in range(len(pts)):
            if j == i or pts[j][0] in used:
                continue
            if pts[i][5] == pts[j][5]:
                continue  # 同侧不成对
            sep = abs(pts[i][4] - pts[j][4])
            if sep > max_foot_sep:
                continue
            if best is None or sep < best[1]:
                best = (j, sep)
        if best is None:
            continue
        j, sep = best
        a_xy, b_xy = (pts[i][1], pts[i][2]), (pts[j][1], pts[j][2])
        z = strike_slip_sense(geom, a_xy, b_xy, lon_m, lat_m)
        pairs.append({
            "ids": (pts[i][0], pts[j][0]),
            "pair": (a_xy, b_xy),
            "z": z,
            "sense": "左行" if z > 0 else "右行",
            "dist_m": (round(pts[i][3], 1), round(pts[j][3], 1)),
            "foot_sep_m": round(sep, 0),
            "foot_arc_m": (round(min(pts[i][4], pts[j][4]), 0),
                           round(max(pts[i][4], pts[j][4]), 0)),
        })
        used.add(pts[i][0])
        used.add(pts[j][0])
    return pairs
