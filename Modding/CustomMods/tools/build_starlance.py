#!/usr/bin/env python3
"""Procedural generator and validator for the Starlance Mk. IV GoF2 Remake ship mod.

Pure Python 3 stdlib + Pillow (PIL). Builds:
  - models/starlance.glb          (glTF 2.0 binary, 6 named PBR materials, no embedded images)
  - textures/*.png                (512x512 diffuse, URP metallicSmoothness, normal, emission)
  - icons/starlance.png           (180x88 shop icon)
  - preview.png                   (640x360 Mods browser banner with all 6 skins)
  - Optional verification sheet written outside the repo via --sheet PATH

Usage:
  python3 Modding/CustomMods/tools/build_starlance.py --validate
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import struct
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

Vec2 = Tuple[float, float]
Vec3 = Tuple[float, float, float]
Color3 = Tuple[float, float, float]

SCRIPT_DIR = Path(__file__).resolve().parent
MOD_DIR = SCRIPT_DIR.parent / "starlance_fighter"
DEFAULT_SHEET = Path(
    "/home/antigravity/.gemini/jetski/brain/"
    "v1/default/jetski_remote_agents_3p_devbox/"
    "ba8b33a3-69b1-4221-82f7-86ed42e3b65e/scratch/starlance_preview_sheet.png"
)

# Material names MUST be mutually non-substring-overlapping because
# ModShips.ApplySkin matches via case-insensitive Contains().
MATERIAL_NAMES = [
    "hull_primary",
    "hull_accent",
    "hull_dark",
    "canopy",
    "engine_core",
    "nav_lights",
]

# Exact mount coordinates (game units, X symmetric, Y up, Z forward [-500..+500])
PRIMARY_MOUNTS = [
    (-85.0, -18.0, 350.0),
    (85.0, -18.0, 350.0),
    (-365.0, -24.0, 155.0),
    (365.0, -24.0, 155.0),
]
SECONDARY_MOUNTS = [
    (-210.0, -48.0, 80.0),
    (210.0, -48.0, 80.0),
]
EXHAUST_MOUNTS = [
    (-118.0, 4.0, -475.0),
    (118.0, 4.0, -475.0),
    (0.0, -14.0, -495.0),
]

# Exact allowed sets from Assets/Scripts/Runtime/Modding/ModContent.cs and
# Assets/Scripts/Runtime/Space/ModBuilding/ModShipKits.cs
SHIP_FIELDS = {
    "id", "override", "name", "description", "race", "armor", "cargo", "price",
    "priceDefault", "slots", "handling", "hangarHeight", "mounts", "model", "icon",
    "modelLength", "modelYaw", "modelPitch", "modelRoll", "modelOffset",
    "engineGlowRadius", "engineGlowColor", "materials", "throttleGlow",
    "extraGlows", "lounge", "dealer", "kaamoDealer", "traffic", "available",
    "npcTurrets", "flightStyle", "flight", "kit", "kitType", "build", "skins",
    "weaponColors", "engineFx", "addParts", "sounds", "integrated", "camera",
    "cockpit", "smoke", "explosionScale", "subsystems", "shieldMaterial",
    "shieldedDamage", "shieldBlocks", "hullDamage", "engineStyle", "es2Engine",
    "hullFactor", "hullRegen", "retreat", "crate", "crateSize", "wreck", "deathFx",
    "deathThroes", "warpIn", "wingmanDevice", "shieldLook", "animations", "driftFx",
    "dockingRole", "canMine", "canHack", "canDockObjects", "turretHitpoints",
    "collisionBoxes", "shipClass", "classTags", "className",
}
SKIN_FIELDS = {
    "id", "name", "types", "engineColor", "materials", "colors", "livery", "decal",
}
SKIN_MATERIAL_FIELDS = {
    "material", "diffuse", "emission", "metallicSmoothness", "specularGlossiness",
    "normal", "color", "emissionColor", "emissionIntensity",
}
MOD_FIELDS = {
    "id", "name", "version", "author", "description", "preview", "credits",
    "dependencies", "tag", "multiplayerIgnore", "multipleSecondaryMounts",
}

# Skin definitions used both for texture generation and software preview rendering.
# Matches ships.json exactly.
SKIN_SPECS = [
    {
        "id": "standard",
        "label": "Standard",
        "primary_png": "textures/skin_standard_primary.png",
        "accent_png": "textures/skin_standard_accent.png",
        "metallic_png": "textures/hull_metallic.png",
        "primary_base": (222, 228, 236),
        "primary_alt": (184, 195, 210),
        "primary_stripe": (38, 92, 178),
        "primary_seam": (108, 118, 134),
        "accent_base": (34, 82, 162),
        "accent_alt": (22, 54, 116),
        "accent_stripe": (146, 198, 245),
        "accent_seam": (14, 34, 72),
        "dark_color": (0.14, 0.16, 0.20),
        "canopy_color": (0.10, 0.24, 0.42),
        "canopy_emit": (0.04, 0.16, 0.30),
        "engine_color": (0.25, 0.72, 1.00),
        "nav_color": (0.25, 0.85, 1.00),
        "emit_tint": (0.22, 0.72, 1.00),
        "metal_scale": 0.55,
        "smooth_base": 0.62,
        "pattern": "terran",
    },
    {
        "id": "crimson_vanguard",
        "label": "Crimson Vanguard",
        "primary_png": "textures/skin_crimson_primary.png",
        "accent_png": "textures/skin_crimson_accent.png",
        "metallic_png": "textures/hull_metallic.png",
        "primary_base": (182, 34, 38),
        "primary_alt": (132, 24, 30),
        "primary_stripe": (42, 42, 48),
        "primary_seam": (64, 14, 18),
        "accent_base": (44, 44, 52),
        "accent_alt": (28, 28, 34),
        "accent_stripe": (228, 182, 72),
        "accent_seam": (18, 18, 22),
        "dark_color": (0.10, 0.10, 0.12),
        "canopy_color": (0.34, 0.12, 0.08),
        "canopy_emit": (0.22, 0.07, 0.02),
        "engine_color": (1.00, 0.44, 0.14),
        "nav_color": (1.00, 0.32, 0.16),
        "emit_tint": (1.00, 0.48, 0.16),
        "metal_scale": 0.60,
        "smooth_base": 0.66,
        "pattern": "diagonal",
    },
    {
        "id": "stealth_obsidian",
        "label": "Stealth Obsidian",
        "primary_png": "textures/skin_obsidian_primary.png",
        "accent_png": "textures/skin_obsidian_accent.png",
        "metallic_png": "textures/skin_obsidian_metallic.png",
        "primary_base": (34, 37, 44),
        "primary_alt": (24, 26, 32),
        "primary_stripe": (108, 62, 186),
        "primary_seam": (14, 15, 20),
        "accent_base": (46, 48, 60),
        "accent_alt": (28, 26, 38),
        "accent_stripe": (146, 86, 245),
        "accent_seam": (16, 14, 24),
        "dark_color": (0.06, 0.06, 0.08),
        "canopy_color": (0.18, 0.10, 0.28),
        "canopy_emit": (0.16, 0.06, 0.30),
        "engine_color": (0.64, 0.28, 1.00),
        "nav_color": (0.76, 0.36, 1.00),
        "emit_tint": (0.68, 0.30, 1.00),
        "metal_scale": 0.25,
        "smooth_base": 0.24,
        "pattern": "hex",
    },
    {
        "id": "vossk_emerald",
        "label": "Vossk Emerald",
        "primary_png": "textures/skin_vossk_primary.png",
        "accent_png": "textures/skin_vossk_accent.png",
        "metallic_png": "textures/hull_metallic.png",
        "primary_base": (28, 118, 86),
        "primary_alt": (20, 84, 62),
        "primary_stripe": (168, 128, 56),
        "primary_seam": (16, 44, 32),
        "accent_base": (162, 122, 48),
        "accent_alt": (118, 84, 32),
        "accent_stripe": (78, 224, 148),
        "accent_seam": (64, 42, 16),
        "dark_color": (0.11, 0.14, 0.10),
        "canopy_color": (0.12, 0.34, 0.20),
        "canopy_emit": (0.05, 0.24, 0.10),
        "engine_color": (0.28, 1.00, 0.46),
        "nav_color": (0.34, 1.00, 0.42),
        "emit_tint": (0.28, 1.00, 0.48),
        "metal_scale": 0.72,
        "smooth_base": 0.70,
        "pattern": "chevron",
    },
    {
        "id": "solar_aegis",
        "label": "Solar Aegis",
        "primary_png": "textures/skin_solar_primary.png",
        "accent_png": "textures/skin_solar_accent.png",
        "metallic_png": "textures/skin_solar_metallic.png",
        "primary_base": (222, 184, 96),
        "primary_alt": (236, 228, 208),
        "primary_stripe": (34, 36, 46),
        "primary_seam": (126, 92, 34),
        "accent_base": (32, 34, 44),
        "accent_alt": (20, 22, 30),
        "accent_stripe": (244, 204, 96),
        "accent_seam": (14, 15, 22),
        "dark_color": (0.12, 0.11, 0.10),
        "canopy_color": (0.34, 0.26, 0.10),
        "canopy_emit": (0.22, 0.16, 0.04),
        "engine_color": (1.00, 0.80, 0.26),
        "nav_color": (1.00, 0.86, 0.38),
        "emit_tint": (1.00, 0.82, 0.32),
        "metal_scale": 0.90,
        "smooth_base": 0.84,
        "pattern": "royal",
    },
    {
        "id": "arctic_interceptor",
        "label": "Arctic Interceptor",
        "primary_png": "textures/skin_arctic_primary.png",
        "accent_png": "textures/skin_arctic_accent.png",
        "metallic_png": "textures/hull_metallic.png",
        "primary_base": (232, 240, 248),
        "primary_alt": (162, 178, 198),
        "primary_stripe": (238, 108, 32),
        "primary_seam": (118, 134, 152),
        "accent_base": (234, 102, 28),
        "accent_alt": (46, 98, 158),
        "accent_stripe": (246, 248, 252),
        "accent_seam": (132, 52, 16),
        "dark_color": (0.18, 0.22, 0.28),
        "canopy_color": (0.08, 0.28, 0.48),
        "canopy_emit": (0.04, 0.22, 0.36),
        "engine_color": (0.36, 0.88, 1.00),
        "nav_color": (1.00, 0.56, 0.18),
        "emit_tint": (0.40, 0.90, 1.00),
        "metal_scale": 0.48,
        "smooth_base": 0.60,
        "pattern": "splinter",
    },
]


# ---------------------------------------------------------------------------
# Vector math helpers
# ---------------------------------------------------------------------------

def v_sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def v_scale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def v_dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def v_len(a: Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def v_norm(a: Vec3) -> Vec3:
    l = v_len(a)
    if l < 1e-12:
        return (0.0, 1.0, 0.0)
    return (a[0] / l, a[1] / l, a[2] / l)


def v_avg(pts: Sequence[Vec3]) -> Vec3:
    n = float(len(pts))
    return (
        sum(p[0] for p in pts) / n,
        sum(p[1] for p in pts) / n,
        sum(p[2] for p in pts) / n,
    )


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def clamp_byte(x: float) -> int:
    return max(0, min(255, int(round(x))))


# ---------------------------------------------------------------------------
# Faceted mesh builder (outward CCW right-handed triangles + box/planar UVs)
# ---------------------------------------------------------------------------

class FacetedMeshBuilder:
    def __init__(self) -> None:
        # Per material: list of (p0, p1, p2, normal, uv0, uv1, uv2)
        self.tris: Dict[str, List[Tuple[Vec3, Vec3, Vec3, Vec3, Vec2, Vec2, Vec2]]] = {
            name: [] for name in MATERIAL_NAMES
        }

    @staticmethod
    def _box_uv(p: Vec3, n: Vec3) -> Vec2:
        """Consistent, distortion-minimal world-scale UV projection mapped to [0, 1]."""
        ax, ay, az = abs(n[0]), abs(n[1]), abs(n[2])
        if ay >= ax and ay >= az:
            # Top / bottom surfaces: wingspan X vs fuselage Z (nose at top/right)
            u = (p[0] + 520.0) / 1040.0
            v = (p[2] + 520.0) / 1040.0
        elif ax >= az:
            # Side surfaces: fuselage Z vs height Y
            u = (p[2] + 520.0) / 1040.0
            v = (p[1] + 220.0) / 560.0
        else:
            # Front / rear faces: wingspan X vs height Y
            u = (p[0] + 520.0) / 1040.0
            v = (p[1] + 220.0) / 560.0
        return (clamp01(u), clamp01(v))

    def add_tri(self, mat: str, p0: Vec3, p1: Vec3, p2: Vec3, outward_hint: Vec3) -> None:
        n = v_cross(v_sub(p1, p0), v_sub(p2, p0))
        area2 = v_len(n)
        if area2 < 1e-4:
            return
        n = v_scale(n, 1.0 / area2)
        if v_dot(n, outward_hint) < 0.0:
            p1, p2 = p2, p1
            n = v_scale(n, -1.0)
        uv0 = self._box_uv(p0, n)
        uv1 = self._box_uv(p1, n)
        uv2 = self._box_uv(p2, n)
        self.tris[mat].append((p0, p1, p2, n, uv0, uv1, uv2))

    def add_quad(self, mat: str, p0: Vec3, p1: Vec3, p2: Vec3, p3: Vec3, outward_hint: Vec3) -> None:
        self.add_tri(mat, p0, p1, p2, outward_hint)
        self.add_tri(mat, p0, p2, p3, outward_hint)

    def add_loft(
        self,
        rings: List[List[Vec3]],
        ring_mats: List[str],
        cap_start_mat: Optional[str] = None,
        cap_end_mat: Optional[str] = None,
        face_mat_fn=None,
    ) -> None:
        """Build a closed or open loft through cross-section rings of equal vertex count.

        Each triangle's outward normal is oriented away from its segment centroid so
        convex/near-convex fuselages, nacelles, wings, and pods are guaranteed CCW outward.
        """
        n_rings = len(rings)
        m = len(rings[0])
        for s in range(n_rings - 1):
            r0 = rings[s]
            r1 = rings[s + 1]
            c0 = v_avg(r0)
            c1 = v_avg(r1)
            seg_c = v_avg([c0, c1])
            seg_axis = v_sub(c1, c0)
            mat_default = ring_mats[s]
            for i in range(m):
                j = (i + 1) % m
                p0, p1, p2, p3 = r0[i], r0[j], r1[j], r1[i]
                f_center = v_avg([p0, p1, p2, p3])
                hint = v_sub(f_center, seg_c)
                # Remove axial component so tapered noses point cleanly outward
                axis_l2 = v_dot(seg_axis, seg_axis)
                if axis_l2 > 1e-6:
                    proj = v_dot(hint, seg_axis) / axis_l2
                    radial = v_sub(hint, v_scale(seg_axis, proj))
                    if v_len(radial) > 1e-4:
                        hint = v_add(v_norm(radial), v_scale(v_norm(hint), 0.2))
                mat = face_mat_fn(s, i, f_center, mat_default) if face_mat_fn else mat_default
                self.add_quad(mat, p0, p1, p2, p3, hint)

        if cap_start_mat is not None and m >= 3:
            c0 = v_avg(rings[0])
            c1 = v_avg(rings[1])
            hint = v_sub(c0, c1)
            for i in range(m):
                j = (i + 1) % m
                self.add_tri(cap_start_mat, c0, rings[0][j], rings[0][i], hint)

        if cap_end_mat is not None and m >= 3:
            ce = v_avg(rings[-1])
            cp = v_avg(rings[-2])
            hint = v_sub(ce, cp)
            for i in range(m):
                j = (i + 1) % m
                self.add_tri(cap_end_mat, ce, rings[-1][i], rings[-1][j], hint)

    def add_box(
        self,
        mat: str,
        cx: float, cy: float, cz: float,
        hx: float, hy: float, hz: float,
    ) -> None:
        v = [
            (cx - hx, cy - hy, cz - hz),
            (cx + hx, cy - hy, cz - hz),
            (cx + hx, cy + hy, cz - hz),
            (cx - hx, cy + hy, cz - hz),
            (cx - hx, cy - hy, cz + hz),
            (cx + hx, cy - hy, cz + hz),
            (cx + hx, cy + hy, cz + hz),
            (cx - hx, cy + hy, cz + hz),
        ]
        self.add_quad(mat, v[0], v[3], v[2], v[1], (0, 0, -1))
        self.add_quad(mat, v[4], v[5], v[6], v[7], (0, 0, 1))
        self.add_quad(mat, v[0], v[4], v[7], v[3], (-1, 0, 0))
        self.add_quad(mat, v[1], v[2], v[6], v[5], (1, 0, 0))
        self.add_quad(mat, v[3], v[7], v[6], v[2], (0, 1, 0))
        self.add_quad(mat, v[0], v[1], v[5], v[4], (0, -1, 0))

    def add_mirror_x(self, fn) -> None:
        for sx in (-1.0, 1.0):
            fn(sx)

    def bounds(self) -> Tuple[Vec3, Vec3]:
        mn = [1e9, 1e9, 1e9]
        mx = [-1e9, -1e9, -1e9]
        for tris in self.tris.values():
            for p0, p1, p2, *_ in tris:
                for p in (p0, p1, p2):
                    for k in range(3):
                        if p[k] < mn[k]:
                            mn[k] = p[k]
                        if p[k] > mx[k]:
                            mx[k] = p[k]
        return tuple(mn), tuple(mx)  # type: ignore[return-value]


def regular_ring(cx: float, cy: float, cz: float, rx: float, ry: float, sides: int, phase: float = 0.0) -> List[Vec3]:
    pts = []
    for i in range(sides):
        a = phase + 2.0 * math.pi * i / sides
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a), cz))
    return pts


def oct_profile(
    z: float,
    top_y: float,
    bot_y: float,
    shoulder_x: float,
    shoulder_y: float,
    mid_x: float,
    mid_y: float,
    chine_x: float,
    chine_y: float,
    top_x: float,
    bot_x: float,
) -> List[Vec3]:
    """Symmetric 8-vertex chined stealth fuselage cross-section."""
    return [
        (-top_x, top_y, z),        # 0 top-left
        (top_x, top_y, z),         # 1 top-right
        (shoulder_x, shoulder_y, z),  # 2 upper-right shoulder
        (mid_x, mid_y, z),         # 3 right chine
        (chine_x, chine_y, z),     # 4 lower-right belly
        (bot_x, bot_y, z),         # 5 bottom-right keel
        (-bot_x, bot_y, z),        # 6 bottom-left keel
        (-chine_x, chine_y, z),    # 7 lower-left belly
        (-mid_x, mid_y, z),        # 8 left chine
        (-shoulder_x, shoulder_y, z),  # 9 upper-left shoulder
    ]


def build_starlance_geometry() -> FacetedMeshBuilder:
    """Build the faceted heavy strike fighter Starlance Mk. IV in game units.

    Bounding box:
      Z: [-500, +500]  (exact 1000.0 length matching modelLength: 1000)
      X: [-510, +510]  (symmetric wingtip blades)
      Y: [-108, +175]  (ventral keel fins to canted V-tail tips)
    """
    b = FacetedMeshBuilder()

    # 1. Main chined stealth fuselage loft (nose Z=+430 back to tail fairing Z=-470)
    fuse_stations = [
        # z,     topY,  botY,  shX,  shY,  midX, midY, chX,  chY,  topX, botX
        (430.0,  10.0, -14.0,  14.0,  7.0,  19.0, -2.0,  14.0, -11.0,  7.0,  7.0),
        (365.0,  26.0, -24.0,  30.0, 18.0,  40.0,  0.0,  30.0, -20.0, 16.0, 15.0),
        (260.0,  46.0, -34.0,  50.0, 32.0,  64.0,  2.0,  48.0, -29.0, 26.0, 28.0),
        (150.0,  56.0, -40.0,  66.0, 42.0,  86.0,  2.0,  64.0, -35.0, 38.0, 38.0),
        (20.0,   62.0, -44.0,  76.0, 48.0, 102.0,  2.0,  76.0, -39.0, 44.0, 44.0),
        (-130.0, 62.0, -46.0,  84.0, 46.0, 118.0,  0.0,  86.0, -42.0, 48.0, 50.0),
        (-285.0, 56.0, -44.0,  92.0, 42.0, 128.0, -2.0,  92.0, -40.0, 44.0, 52.0),
        (-405.0, 42.0, -42.0,  74.0, 30.0,  96.0, -8.0,  74.0, -38.0, 32.0, 42.0),
        (-465.0, 26.0, -38.0,  46.0, 14.0,  56.0,-14.0,  44.0, -34.0, 22.0, 26.0),
    ]
    fuse_rings = [oct_profile(*st) for st in fuse_stations]
    fuse_mats = ["hull_primary"] * (len(fuse_rings) - 1)

    def fuse_face_mat(s: int, i: int, _fc: Vec3, default: str) -> str:
        # Dorsal spine accent stripe behind cockpit and dark belly keel
        if i == 0 and s >= 4:
            return "hull_accent"
        if i in (1, 9) and s in (1, 2):
            return "hull_accent"
        if i == 5 and s >= 2:
            return "hull_dark"
        return default

    b.add_loft(
        fuse_rings,
        fuse_mats,
        cap_start_mat=None,
        cap_end_mat="hull_dark",
        face_mat_fn=fuse_face_mat,
    )

    # Sharp dark radar nosecone (+430 to exact tip +500)
    nose_ring0 = oct_profile(*fuse_stations[0])
    nose_ring1 = regular_ring(0.0, -2.0, 476.0, 8.5, 6.5, 10, phase=math.pi / 2.0 - math.pi / 10.0)
    nose_tip = (0.0, -2.0, 500.0)
    b.add_loft([nose_ring0, nose_ring1], ["hull_dark"], cap_start_mat=None, cap_end_mat=None)
    # Connect nose_ring1 to exact nose tip point
    c_prev = v_avg(nose_ring1)
    for i in range(10):
        j = (i + 1) % 10
        p0, p1 = nose_ring1[i], nose_ring1[j]
        fc = v_avg([p0, p1, nose_tip])
        radial = v_sub(fc, (0.0, -2.0, fc[2]))
        b.add_tri("hull_dark", p0, p1, nose_tip, v_add(v_norm(radial), (0.0, 0.0, 0.35)))

    # Dorsal spine aerodynamic fairing ridge behind canopy
    spine_rings = [
        [(-20, 60, -85), (20, 60, -85), (14, 78, -85), (-14, 78, -85)],
        [(-22, 60, -170), (22, 60, -170), (13, 82, -170), (-13, 82, -170)],
        [(-18, 54, -290), (18, 54, -290), (9, 72, -290), (-9, 72, -290)],
        [(-12, 42, -390), (12, 42, -390), (5, 52, -390), (-5, 52, -390)],
    ]
    b.add_loft(
        spine_rings,
        ["hull_primary", "hull_accent", "hull_primary"],
        cap_start_mat="hull_dark",
        cap_end_mat="hull_dark",
    )

    # 2. Raised stealth glass cockpit canopy + structural frame ribs
    def canopy_ring(z: float, base_y: float, peak_y: float, hw: float, mid_w: float, mid_y: float) -> List[Vec3]:
        return [
            (-hw, base_y, z),
            (hw, base_y, z),
            (mid_w, mid_y, z),
            (hw * 0.42, peak_y, z),
            (-hw * 0.42, peak_y, z),
            (-mid_w, mid_y, z),
        ]

    canopy_stations = [
        (238.0, 42.0, 56.0, 26.0, 24.0, 49.0),
        (182.0, 49.0, 86.0, 38.0, 34.0, 72.0),
        (110.0, 53.0, 108.0, 45.0, 40.0, 88.0),
        (30.0,  56.0, 114.0, 46.0, 41.0, 92.0),
        (-40.0, 56.0, 94.0,  38.0, 33.0, 79.0),
        (-98.0, 56.0, 68.0,  24.0, 20.0, 63.0),
    ]
    canopy_rings = [canopy_ring(*st) for st in canopy_stations]

    def canopy_face_mat(s: int, i: int, _fc: Vec3, _default: str) -> str:
        # Bottom face hidden inside hull, rear collar dark structural armor
        if i == 0:
            return "hull_dark"
        if s == 4 and i in (1, 5):
            return "hull_dark"
        return "canopy"

    b.add_loft(
        canopy_rings,
        ["canopy"] * (len(canopy_rings) - 1),
        cap_start_mat="hull_dark",
        cap_end_mat="hull_dark",
        face_mat_fn=canopy_face_mat,
    )

    # Structural canopy frame arches (dark framing strips slightly proud of glass)
    for z, base_y, peak_y, hw, mid_w, mid_y in (canopy_stations[1], canopy_stations[3]):
        r_a = canopy_ring(z + 4.5, base_y, peak_y + 2.8, hw + 2.2, mid_w + 2.0, mid_y + 2.4)
        r_b = canopy_ring(z - 4.5, base_y, peak_y + 2.8, hw + 2.2, mid_w + 2.0, mid_y + 2.4)
        b.add_loft([r_a, r_b], ["hull_dark"], cap_start_mat="hull_dark", cap_end_mat="hull_dark")
    # Canopy side sills
    for sx in (-1.0, 1.0):
        sill_rings = [
            [
                (sx * (hw - 4.0), by - 2.0, z),
                (sx * (hw + 6.0), by - 2.0, z),
                (sx * (hw + 4.0), by + 7.0, z),
                (sx * (hw - 3.0), by + 7.0, z),
            ]
            for (z, by, _py, hw, _mw, _my) in canopy_stations
        ]
        b.add_loft(sill_rings, ["hull_dark"] * (len(sill_rings) - 1), cap_start_mat="hull_dark", cap_end_mat="hull_dark")

    # 3. Forward stealth canards (mirrored left/right)
    def add_canard(sx: float) -> None:
        # Thin diamond airfoil swept back
        def foil(x: float, z_le: float, z_te: float, y: float, th: float) -> List[Vec3]:
            zm = 0.60 * z_le + 0.40 * z_te
            return [
                (x, y, z_le),
                (x, y + th, zm),
                (x, y, z_te),
                (x, y - th * 0.7, zm),
            ]
        r0 = foil(sx * 54.0, 295.0, 175.0, 6.0, 9.0)
        r1 = foil(sx * 126.0, 240.0, 165.0, 2.0, 6.0)
        r2 = foil(sx * 182.0, 194.0, 152.0, -3.0, 3.2)
        b.add_loft([r0, r1, r2], ["hull_accent", "hull_accent"], cap_start_mat="hull_dark", cap_end_mat="hull_accent")
    b.add_mirror_x(add_canard)

    # 4. Flanking twin intake nacelles (outer primary armor, accent lip collar, dark intake face)
    def add_nacelle(sx: float) -> None:
        def nac_ring(z: float, cx: float, cy: float, w_in: float, w_out: float, h_up: float, h_dn: float) -> List[Vec3]:
            return [
                (sx * (cx - w_in),  cy + h_up * 0.85, z),
                (sx * (cx + w_out * 0.72), cy + h_up, z),
                (sx * (cx + w_out), cy + h_up * 0.10, z),
                (sx * (cx + w_out * 0.82), cy - h_dn, z),
                (sx * (cx - w_in),  cy - h_dn * 0.90, z),
                (sx * (cx - w_in),  cy, z),
            ]

        nac_stations = [
            (196.0, 114.0,  2.0, 36.0, 44.0, 34.0, 34.0),  # sharp intake lip
            (130.0, 120.0,  2.0, 42.0, 50.0, 40.0, 38.0),
            (-20.0, 124.0,  3.0, 48.0, 56.0, 44.0, 40.0),
            (-210.0,122.0,  4.0, 52.0, 58.0, 46.0, 42.0),
            (-360.0,118.0,  4.0, 54.0, 56.0, 44.0, 42.0),
            (-420.0,118.0,  4.0, 50.0, 50.0, 40.0, 39.0),
        ]
        rings = [nac_ring(*st) for st in nac_stations]

        def nac_mat(s: int, i: int, _fc: Vec3, default: str) -> str:
            if s == 0 and i in (0, 1, 2):
                return "hull_accent"
            if i == 3:
                return "hull_dark"
            if s == 2 and i == 1:
                return "hull_accent"
            return default

        b.add_loft(rings, ["hull_primary"] * (len(rings) - 1), cap_start_mat="hull_dark", cap_end_mat="hull_dark", face_mat_fn=nac_mat)

        # Dark recessed intake cowl plate inside lip + splitter vane
        b.add_box("hull_dark", sx * 122.0, 2.0, 198.0, 24.0, 22.0, 6.0)
        b.add_box("hull_accent", sx * 122.0, 30.0, 185.0, 28.0, 5.0, 18.0)

        # Small forward shoulder nav light bar
        b.add_box("nav_lights", sx * 158.0, 20.0, 118.0, 4.5, 4.5, 16.0)

    b.add_mirror_x(add_nacelle)

    # 5. Swept-back tapered delta wings + leading-edge accent + elevons + canted wingtip blades
    def add_wing(sx: float) -> None:
        def wing_foil(x: float, z_le: float, z_te: float, y: float, th_up: float, th_dn: float) -> List[Vec3]:
            z_m1 = z_le * 0.68 + z_te * 0.32
            z_m2 = z_le * 0.30 + z_te * 0.70
            return [
                (sx * x, y, z_le),
                (sx * x, y + th_up, z_m1),
                (sx * x, y + th_up * 0.72, z_m2),
                (sx * x, y, z_te),
                (sx * x, y - th_dn * 0.68, z_m2),
                (sx * x, y - th_dn, z_m1),
            ]

        w0 = wing_foil(145.0,  112.0, -372.0,  -2.0, 21.0, 17.0)
        w1 = wing_foil(275.0,   -4.0, -354.0,  -8.0, 16.0, 13.0)
        w2 = wing_foil(390.0, -108.0, -342.0, -14.0, 11.5,  9.5)
        w3 = wing_foil(474.0, -182.0, -334.0, -18.0,  7.5,  6.5)

        def wing_mat(s: int, i: int, _fc: Vec3, default: str) -> str:
            # Leading-edge upper strip accent, trailing flap dark
            if i in (0, 5):
                return "hull_accent"
            if i in (2, 3):
                return "hull_dark" if s in (0, 1) and i == 3 else default
            return default

        b.add_loft([w0, w1, w2, w3], ["hull_primary", "hull_primary", "hull_primary"], cap_start_mat=None, cap_end_mat="hull_dark", face_mat_fn=wing_mat)

        # Raised leading-edge accent cuff from root to mid-wing
        l0 = wing_foil(155.0,  114.0,   38.0,  -1.5, 22.8, 17.5)
        l1 = wing_foil(330.0,  -44.0, -108.0, -10.5, 14.5, 11.5)
        l2 = wing_foil(472.0, -180.0, -218.0, -17.8,  8.5,  7.2)
        b.add_loft([l0, l1, l2], ["hull_accent", "hull_accent"], cap_start_mat="hull_accent", cap_end_mat="hull_accent")

        # Elevon trailing-edge dark control panels
        e0 = wing_foil(182.0, -318.0, -380.0, -4.0, 9.5, 7.5)
        e1 = wing_foil(420.0, -296.0, -346.0, -15.5, 6.0, 5.0)
        b.add_loft([e0, e1], ["hull_dark"], cap_start_mat="hull_dark", cap_end_mat="hull_dark")

        # Wingtip canted stabilizer blades (upward + slight downward winglet, reaches exact X = +-510)
        def blade_ring(t: float) -> List[Vec3]:
            # t = 0 at wingtip root, 1 at upper blade tip, -0.45 at lower finlet tip
            x = sx * (474.0 + 36.0 * max(0.0, t) + 12.0 * max(0.0, -t))
            y = -18.0 + 96.0 * t
            z_le = -186.0 - 118.0 * max(0.0, t) - 70.0 * max(0.0, -t)
            z_te = -340.0 - 60.0 * max(0.0, t) - 24.0 * max(0.0, -t)
            th = 6.2 - 3.0 * abs(t)
            return [
                (x - sx * th, y, z_le),
                (x + sx * th, y, z_le * 0.55 + z_te * 0.45),
                (x + sx * th, y, z_te),
                (x - sx * th, y, z_te),
            ]

        bl_bot = blade_ring(-0.42)
        bl_mid = blade_ring(0.0)
        bl_top = blade_ring(1.0)
        b.add_loft([bl_bot, bl_mid, bl_top], ["hull_dark", "hull_primary"], cap_start_mat="hull_dark", cap_end_mat="hull_accent")
        # Wingtip navigation strobe bar
        b.add_box("nav_lights", sx * 506.0, 74.0, -352.0, 4.0, 6.0, 26.0)

    b.add_mirror_x(add_wing)

    # 6. Twin canted V-tail dorsal fins (reach exact Y=+175) + ventral keel skegs (reach Y=-108)
    def add_tails(sx: float) -> None:
        def vfin_ring(x: float, y: float, z_le: float, z_te: float, th: float) -> List[Vec3]:
            zm = z_le * 0.62 + z_te * 0.38
            return [
                (sx * x, y, z_le),
                (sx * (x + th), y - th * 0.32, zm),
                (sx * x, y, z_te),
                (sx * (x - th), y + th * 0.32, zm),
            ]

        t0 = vfin_ring(132.0,  36.0, -198.0, -412.0, 14.5)
        t1 = vfin_ring(176.0, 112.0, -264.0, -428.0, 10.5)
        t2 = vfin_ring(214.0, 175.0, -328.0, -442.0,  6.5)
        b.add_loft(
            [t0, t1, t2],
            ["hull_primary", "hull_accent"],
            cap_start_mat=None,
            cap_end_mat="hull_accent",
            face_mat_fn=lambda s, i, _fc, d: "hull_accent" if i in (0, 3) else d,
        )
        # Dorsal V-tail tip nav beacon
        b.add_box("nav_lights", sx * 214.0, 171.0, -386.0, 6.0, 4.5, 24.0)

        # Ventral keel skeg (reaches Y=-108)
        k0 = vfin_ring(122.0,  -38.0, -238.0, -398.0, 8.5)
        k1 = vfin_ring(138.0, -108.0, -304.0, -416.0, 4.5)
        b.add_loft([k0, k1], ["hull_dark"], cap_start_mat=None, cap_end_mat="hull_dark")

    b.add_mirror_x(add_tails)

    # 7. Physical weapon pods exactly aligned with PRIMARY_MOUNTS & SECONDARY_MOUNTS
    def add_weapons(sx: float) -> None:
        # Inner cheek primary cannon pod -> muzzle ends at (sx*85, -18, 350)
        cx, cy = sx * 85.0, -18.0
        b.add_box("hull_dark", sx * 68.0, -14.0, 185.0, 14.0, 10.0, 58.0)  # pylon cheek fairing
        pod_r0 = regular_ring(cx, cy, 118.0, 14.0, 14.0, 8, phase=math.pi / 8.0)
        pod_r1 = regular_ring(cx, cy, 248.0, 13.0, 13.0, 8, phase=math.pi / 8.0)
        b.add_loft([pod_r0, pod_r1], ["hull_primary"], cap_start_mat="hull_dark", cap_end_mat="hull_dark")
        brl_r0 = regular_ring(cx, cy, 248.0, 6.2, 6.2, 8)
        brl_r1 = regular_ring(cx, cy, 350.0, 5.0, 5.0, 8)
        b.add_loft([brl_r0, brl_r1], ["hull_dark"], cap_start_mat=None, cap_end_mat="hull_dark")
        # Accent cooling collar
        col_r0 = regular_ring(cx, cy, 274.0, 9.0, 9.0, 8)
        col_r1 = regular_ring(cx, cy, 306.0, 9.0, 9.0, 8)
        b.add_loft([col_r0, col_r1], ["hull_accent"], cap_start_mat="hull_dark", cap_end_mat="hull_dark")

        # Mid-wing heavy primary cannon pod -> muzzle ends at (sx*365, -24, 155)
        wx, wy = sx * 365.0, -24.0
        b.add_box("hull_dark", wx, -12.0, -90.0, 9.0, 18.0, 64.0)  # underwing pylon strut
        wp0 = regular_ring(wx, wy, -148.0, 18.0, 16.0, 8, phase=math.pi / 8.0)
        wp1 = regular_ring(wx, wy,   36.0, 19.0, 16.0, 8, phase=math.pi / 8.0)
        wp2 = regular_ring(wx, wy,   56.0, 12.0, 11.0, 8, phase=math.pi / 8.0)
        b.add_loft([wp0, wp1, wp2], ["hull_primary", "hull_accent"], cap_start_mat="hull_dark", cap_end_mat="hull_dark")
        wb0 = regular_ring(wx, wy,  56.0, 7.2, 7.2, 8)
        wb1 = regular_ring(wx, wy, 155.0, 5.8, 5.8, 8)
        b.add_loft([wb0, wb1], ["hull_dark"], cap_start_mat=None, cap_end_mat="hull_dark")
        wc0 = regular_ring(wx, wy,  92.0, 10.5, 10.5, 8)
        wc1 = regular_ring(wx, wy, 120.0, 10.5, 10.5, 8)
        b.add_loft([wc0, wc1], ["hull_accent"], cap_start_mat="hull_dark", cap_end_mat="hull_dark")

        # Underwing secondary missile launcher pod -> front face at (sx*210, -48, 80)
        mx, my = sx * 210.0, -48.0
        b.add_box("hull_dark", mx, -24.0, -24.0, 10.0, 22.0, 68.0)  # missile pylon
        mp0 = regular_ring(mx, my, -138.0, 28.0, 22.0, 6, phase=0.0)
        mp1 = regular_ring(mx, my,   52.0, 29.0, 23.0, 6, phase=0.0)
        mp2 = regular_ring(mx, my,   80.0, 24.0, 19.0, 6, phase=0.0)
        b.add_loft([mp0, mp1, mp2], ["hull_primary", "hull_accent"], cap_start_mat="hull_dark", cap_end_mat="hull_dark")

    b.add_mirror_x(add_weapons)

    # 8. Thruster bells + recessed glowing engine_core discs
    # Twin main hexagonal thruster bells at (+-118, 4), rim ending at Z=-475, core disc at Z=-462
    def add_main_nozzle(sx: float) -> None:
        cx, cy = sx * 118.0, 4.0
        nr0 = regular_ring(cx, cy, -412.0, 50.0, 42.0, 6, phase=0.0)
        nr1 = regular_ring(cx, cy, -448.0, 52.0, 44.0, 6, phase=0.0)
        nr2 = regular_ring(cx, cy, -475.0, 46.0, 38.0, 6, phase=0.0)
        b.add_loft(
            [nr0, nr1, nr2],
            ["hull_dark", "hull_accent"],
            cap_start_mat="hull_dark",
            cap_end_mat=None,
        )
        # Inner dark nozzle collar ring capping back to recessed engine core
        inner = regular_ring(cx, cy, -462.0, 38.0, 31.0, 6, phase=0.0)
        for i in range(6):
            j = (i + 1) % 6
            b.add_quad("hull_dark", nr2[i], nr2[j], inner[j], inner[i], (0.0, 0.0, -1.0))
        # Glowing hexagonal engine_core diffuser disc facing -Z
        core_c = (cx, cy, -462.0)
        for i in range(6):
            j = (i + 1) % 6
            b.add_tri("engine_core", core_c, inner[j], inner[i], (0.0, 0.0, -1.0))

    b.add_mirror_x(add_main_nozzle)

    # Center auxiliary vectoring nozzle at (0, -14), lip hits exact Z=-500, mount at -495
    cr0 = regular_ring(0.0, -14.0, -458.0, 38.0, 29.0, 8, phase=math.pi / 8.0)
    cr1 = regular_ring(0.0, -14.0, -486.0, 36.0, 27.0, 8, phase=math.pi / 8.0)
    cr2 = regular_ring(0.0, -14.0, -500.0, 32.0, 24.0, 8, phase=math.pi / 8.0)
    b.add_loft([cr0, cr1, cr2], ["hull_dark", "hull_accent"], cap_start_mat="hull_dark", cap_end_mat=None)
    c_inner = regular_ring(0.0, -14.0, -490.0, 26.0, 19.0, 8, phase=math.pi / 8.0)
    for i in range(8):
        j = (i + 1) % 8
        b.add_quad("hull_dark", cr2[i], cr2[j], c_inner[j], c_inner[i], (0.0, 0.0, -1.0))
    c_center = (0.0, -14.0, -490.0)
    for i in range(8):
        j = (i + 1) % 8
        b.add_tri("engine_core", c_center, c_inner[j], c_inner[i], (0.0, 0.0, -1.0))

    return b


# ---------------------------------------------------------------------------
# glTF 2.0 binary (.glb) writer (no embedded images)
# ---------------------------------------------------------------------------

def _pad4(data: bytes, fill: bytes) -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + fill * (4 - rem)


def export_glb(builder: FacetedMeshBuilder, path: Path) -> None:
    bin_parts: List[bytes] = []
    buffer_views: List[dict] = []
    accessors: List[dict] = []
    materials: List[dict] = []
    primitives: List[dict] = []

    offset = 0

    def append_bytes(raw: bytes, target: Optional[int] = None) -> int:
        nonlocal offset
        padded = _pad4(raw, b"\x00")
        bv = {"buffer": 0, "byteOffset": offset, "byteLength": len(raw)}
        if target is not None:
            bv["target"] = target
        idx = len(buffer_views)
        buffer_views.append(bv)
        bin_parts.append(padded)
        offset += len(padded)
        return idx

    default_std = SKIN_SPECS[0]
    mat_defaults = {
        "hull_primary": (
            [c / 255.0 for c in default_std["primary_base"]] + [1.0], 0.45, 0.42, [0.0, 0.0, 0.0]
        ),
        "hull_accent": (
            [c / 255.0 for c in default_std["accent_base"]] + [1.0], 0.55, 0.36, [0.0, 0.0, 0.0]
        ),
        "hull_dark": (
            list(default_std["dark_color"]) + [1.0], 0.65, 0.50, [0.0, 0.0, 0.0]
        ),
        "canopy": (
            list(default_std["canopy_color"]) + [1.0], 0.78, 0.06, list(default_std["canopy_emit"])
        ),
        "engine_core": (
            list(default_std["engine_color"]) + [1.0], 0.0, 0.20, [c * 1.4 for c in default_std["engine_color"]]
        ),
        "nav_lights": (
            list(default_std["nav_color"]) + [1.0], 0.0, 0.20, [c * 1.3 for c in default_std["nav_color"]]
        ),
    }

    for mat_idx, name in enumerate(MATERIAL_NAMES):
        base_col, metal, rough, emit = mat_defaults[name]
        mat_def = {
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorFactor": [round(x, 4) for x in base_col],
                "metallicFactor": metal,
                "roughnessFactor": rough,
            },
        }
        if max(emit) > 0.0:
            mat_def["emissiveFactor"] = [round(min(1.0, x), 4) for x in emit]
        materials.append(mat_def)

        tri_list = builder.tris[name]
        if not tri_list:
            continue

        pos_buf = bytearray()
        nrm_buf = bytearray()
        uv_buf = bytearray()
        idx_buf = bytearray()

        mn = [1e9, 1e9, 1e9]
        mx = [-1e9, -1e9, -1e9]
        vi = 0
        for p0, p1, p2, n, uv0, uv1, uv2 in tri_list:
            for p, uv in ((p0, uv0), (p1, uv1), (p2, uv2)):
                pos_buf += struct.pack("<3f", p[0], p[1], p[2])
                nrm_buf += struct.pack("<3f", n[0], n[1], n[2])
                uv_buf += struct.pack("<2f", uv[0], uv[1])
                for k in range(3):
                    if p[k] < mn[k]:
                        mn[k] = p[k]
                    if p[k] > mx[k]:
                        mx[k] = p[k]
                idx_buf += struct.pack("<I", vi)
                vi += 1

        bv_pos = append_bytes(bytes(pos_buf), target=34962)
        bv_nrm = append_bytes(bytes(nrm_buf), target=34962)
        bv_uv = append_bytes(bytes(uv_buf), target=34962)
        bv_idx = append_bytes(bytes(idx_buf), target=34963)

        acc_pos = len(accessors)
        accessors.append({
            "bufferView": bv_pos,
            "componentType": 5126,  # FLOAT
            "count": vi,
            "type": "VEC3",
            "min": [round(x, 4) for x in mn],
            "max": [round(x, 4) for x in mx],
        })
        acc_nrm = len(accessors)
        accessors.append({
            "bufferView": bv_nrm,
            "componentType": 5126,
            "count": vi,
            "type": "VEC3",
        })
        acc_uv = len(accessors)
        accessors.append({
            "bufferView": bv_uv,
            "componentType": 5126,
            "count": vi,
            "type": "VEC2",
        })
        acc_idx = len(accessors)
        accessors.append({
            "bufferView": bv_idx,
            "componentType": 5125,  # UNSIGNED_INT
            "count": vi,
            "type": "SCALAR",
        })

        primitives.append({
            "attributes": {
                "POSITION": acc_pos,
                "NORMAL": acc_nrm,
                "TEXCOORD_0": acc_uv,
            },
            "indices": acc_idx,
            "material": mat_idx,
            "mode": 4,  # TRIANGLES
        })

    bin_blob = _pad4(b"".join(bin_parts), b"\x00")
    gltf = {
        "asset": {"version": "2.0", "generator": "build_starlance.py"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "starlance_hull", "mesh": 0}],
        "meshes": [{"name": "starlance_mesh", "primitives": primitives}],
        "materials": materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_blob)}],
    }

    json_blob = _pad4(json.dumps(gltf, separators=(",", ":")).encode("utf-8"), b" ")
    total_len = 12 + 8 + len(json_blob) + 8 + len(bin_blob)

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total_len))
        f.write(struct.pack("<II", len(json_blob), 0x4E4F534A))
        f.write(json_blob)
        f.write(struct.pack("<II", len(bin_blob), 0x004E4942))
        f.write(bin_blob)


# ---------------------------------------------------------------------------
# Procedural 512x512 PBR PNG textures
# ---------------------------------------------------------------------------

TEX_SIZE = 512


def _build_panel_height_map(size: int = TEX_SIZE) -> Tuple[List[List[float]], List[List[bool]], List[List[bool]]]:
    """Generate shared armor panel seams, hatches, louvers, and rivet points."""
    height = [[1.0 for _ in range(size)] for _ in range(size)]
    seam_mask = [[False for _ in range(size)] for _ in range(size)]
    rivet_mask = [[False for _ in range(size)] for _ in range(size)]

    # Major longitudinal & chordwise panel grid lines
    h_lines = [64, 128, 192, 256, 320, 384, 448]
    v_lines = [48, 112, 176, 256, 336, 400, 464]

    for y in h_lines:
        for dy in (-1, 0, 1):
            yy = (y + dy) % size
            for x in range(size):
                height[yy][x] = 0.25 if dy == 0 else 0.62
                if dy == 0:
                    seam_mask[yy][x] = True

    for x in v_lines:
        for dx in (-1, 0, 1):
            xx = (x + dx) % size
            for y in range(size):
                if height[y][xx] > (0.25 if dx == 0 else 0.62):
                    height[y][xx] = 0.25 if dx == 0 else 0.62
                if dx == 0:
                    seam_mask[y][xx] = True

    # Diagonal wing-sweep seams & armor hatches
    for t in range(size):
        for offset in (0, 256):
            for dx in (0, 1):
                xx = (t + dx) % size
                yy = (t // 2 + offset) % size
                height[yy][xx] = min(height[yy][xx], 0.30)
                seam_mask[yy][xx] = True

    # Inspection hatches
    hatches = [(134, 142, 170, 176), (342, 142, 378, 176), (206, 272, 306, 308)]
    for x0, y0, x1, y1 in hatches:
        for x in range(x0, x1 + 1):
            for y in (y0, y1):
                height[y][x] = 0.22
                seam_mask[y][x] = True
        for y in range(y0, y1 + 1):
            for x in (x0, x1):
                height[y][x] = 0.22
                seam_mask[y][x] = True

    # Cooling louver slits near rear
    for lx in (96, 392):
        for ly in range(338, 378, 6):
            for x in range(lx, lx + 24):
                height[ly][x] = 0.15
                seam_mask[ly][x] = True

    # Crisp rivets along panel edges
    for y in h_lines:
        for x in range(16, size, 32):
            for ry in (y - 5, y + 5):
                if 0 <= ry < size:
                    rivet_mask[ry][x] = True
                    height[ry][x] = 1.15
    for x in v_lines:
        for y in range(16, size, 32):
            for rx in (x - 5, x + 5):
                if 0 <= rx < size:
                    rivet_mask[y][rx] = True
                    height[y][rx] = 1.15

    return height, seam_mask, rivet_mask


def generate_shared_maps(tex_dir: Path, height, seam_mask, rivet_mask) -> None:
    size = len(height)

    # 1. Tangent-space normal map (neutral (128, 128, 255))
    nrm_img = Image.new("RGB", (size, size))
    npx = nrm_img.load()
    strength = 2.6
    for y in range(size):
        ym = (y - 1) % size
        yp = (y + 1) % size
        for x in range(size):
            xm = (x - 1) % size
            xp = (x + 1) % size
            dx = (height[y][xp] - height[y][xm]) * strength
            dy = (height[yp][x] - height[ym][x]) * strength
            nx, ny, nz = -dx, dy, 1.0
            ln = math.sqrt(nx * nx + ny * ny + nz * nz)
            npx[x, y] = (
                clamp_byte((nx / ln * 0.5 + 0.5) * 255.0),
                clamp_byte((ny / ln * 0.5 + 0.5) * 255.0),
                clamp_byte((nz / ln * 0.5 + 0.5) * 255.0),
            )
    nrm_img.save(tex_dir / "hull_normal.png", "PNG")

    # 2. URP MetallicSmoothness maps: R = metallic, A = smoothness (paired with smoothness=1.0)
    def save_ms(filename: str, base_metal: float, base_smooth: float, seam_smooth: float, rivet_metal: float) -> None:
        img = Image.new("RGBA", (size, size))
        px = img.load()
        for y in range(size):
            for x in range(size):
                if seam_mask[y][x]:
                    r = base_metal * 0.45
                    a = seam_smooth
                elif rivet_mask[y][x]:
                    r = rivet_metal
                    a = min(0.95, base_smooth + 0.18)
                else:
                    # Slight panel-by-panel roughness variation
                    pvar = (((x // 64) * 7 + (y // 64) * 13) % 5 - 2) * 0.025
                    r = clamp01(base_metal + pvar * 0.7)
                    a = clamp01(base_smooth + pvar)
                rb = clamp_byte(r * 255.0)
                ab = clamp_byte(a * 255.0)
                px[x, y] = (rb, 0, 0, ab)
        img.save(tex_dir / filename, "PNG")

    save_ms("hull_metallic.png", 0.50, 0.62, 0.24, 0.88)
    save_ms("skin_obsidian_metallic.png", 0.24, 0.22, 0.10, 0.52)
    save_ms("skin_solar_metallic.png", 0.88, 0.84, 0.34, 0.96)

    # 3. Subtle emission telemetry/vent slits mask (tinted by emissionColor per skin)
    em_img = Image.new("RGB", (size, size), (0, 0, 0))
    ed = ImageDraw.Draw(em_img)
    # Symmetrical wing/spine telemetry slits
    slits = [
        (140, 152, 164, 156), (348, 152, 372, 156),
        (216, 286, 296, 290),
        (98, 344, 118, 347), (98, 356, 118, 359), (98, 368, 118, 371),
        (394, 344, 414, 347), (394, 356, 414, 359), (394, 368, 414, 371),
        (60, 210, 82, 213), (430, 210, 452, 213),
    ]
    for box in slits:
        ed.rectangle(box, fill=(255, 255, 255))
    glow = em_img.filter(ImageFilter.GaussianBlur(radius=1.4))
    gpx = glow.load()
    epx = em_img.load()
    for y in range(size):
        for x in range(size):
            v = min(255, max(epx[x, y][0], int(gpx[x, y][0] * 1.1)))
            epx[x, y] = (v, v, v)
    em_img.save(tex_dir / "hull_emission.png", "PNG")


def _blend(c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float) -> Tuple[int, int, int]:
    t = clamp01(t)
    return (
        clamp_byte(c1[0] + (c2[0] - c1[0]) * t),
        clamp_byte(c1[1] + (c2[1] - c1[1]) * t),
        clamp_byte(c1[2] + (c2[2] - c1[2]) * t),
    )


def generate_skin_texture(
    out_path: Path,
    base: Tuple[int, int, int],
    alt: Tuple[int, int, int],
    stripe: Tuple[int, int, int],
    seam: Tuple[int, int, int],
    pattern: str,
    is_accent: bool,
    seam_mask,
    rivet_mask,
    seed: int,
) -> None:
    size = TEX_SIZE
    rng = random.Random(seed)
    # Build crisp base canvas with subtle panel tone variation
    img = Image.new("RGB", (size, size), base)
    draw = ImageDraw.Draw(img)

    for py in range(0, size, 64):
        for px in range(0, size, 64):
            tone = rng.uniform(0.0, 0.16)
            col = _blend(base, alt, tone)
            draw.rectangle((px, py, px + 63, py + 63), fill=col)

    # Distinct sleek liveries per skin (let 3D hull_accent carry bold trim while primary stays crisp)
    if pattern == "terran":
        if not is_accent:
            # Subtle cool-grey fuselage armor panels + clean twin thin wing pinstripes
            draw.rectangle((0, 0, size, 88), fill=_blend(base, alt, 0.35))
            draw.rectangle((0, 424, size, size), fill=_blend(base, alt, 0.35))
            draw.rectangle((0, 248, size, 260), fill=_blend(base, stripe, 0.85))
            draw.rectangle((0, 236, size, 240), fill=alt)
            draw.rectangle((0, 268, size, 272), fill=alt)
        else:
            draw.rectangle((0, 248, size, 262), fill=stripe)
    elif pattern == "diagonal":
        if not is_accent:
            # Deep crimson plates with a single bold diagonal charcoal-and-gold squadron flash
            draw.polygon([(120, 0), (195, 0), (75, size), (0, size)], fill=stripe)
            draw.polygon([(110, 0), (118, 0), (-2, size), (-10, size)], fill=(228, 182, 72))
            draw.polygon([(350, 0), (415, 0), (295, size), (230, size)], fill=_blend(base, alt, 0.65))
        else:
            draw.rectangle((0, 246, size, 264), fill=stripe)
            draw.rectangle((0, 238, size, 242), fill=(228, 182, 72))
    elif pattern == "hex":
        # Subtle stealth hex weave with faint ultraviolet panel edge lines
        rad = 32
        dy = int(rad * 1.5)
        dx = int(rad * math.sqrt(3))
        for row in range(size // dy + 2):
            oy = row * dy
            ox_shift = (dx // 2) if (row % 2 == 1) else 0
            for col in range(size // dx + 2):
                ox = col * dx + ox_shift
                pts = [
                    (ox + rad * math.cos(math.pi / 6 + i * math.pi / 3),
                     oy + rad * math.sin(math.pi / 6 + i * math.pi / 3))
                    for i in range(6)
                ]
                draw.polygon(pts, fill=_blend(base, alt, rng.uniform(0.05, 0.55)), outline=seam)
        if is_accent:
            draw.rectangle((0, 250, size, 262), fill=stripe)
    elif pattern == "chevron":
        if not is_accent:
            # Smooth emerald plating with subtle darker jade bands + twin bronze chevrons
            draw.polygon([(0, 210), (256, 128), (512, 210), (512, 246), (256, 164), (0, 246)], fill=alt)
            draw.polygon([(0, 310), (256, 228), (512, 310), (512, 330), (256, 248), (0, 330)], fill=stripe)
        else:
            draw.rectangle((0, 250, size, 262), fill=stripe)
    elif pattern == "royal":
        # Ceremonial pearl-ivory flanks + rich champagne gold spine + crisp obsidian trim
        if not is_accent:
            draw.rectangle((0, 0, size, 128), fill=alt)
            draw.rectangle((0, 384, size, size), fill=alt)
            draw.rectangle((0, 128, size, 138), fill=stripe)
            draw.rectangle((0, 374, size, 384), fill=stripe)
            draw.rectangle((246, 0, 266, size), fill=stripe)
        else:
            draw.rectangle((0, 246, size, 266), fill=stripe)
    elif pattern == "splinter":
        if not is_accent:
            # Clean oversized angular arctic splinter camo blocks
            polys = [
                [(0, 0), (210, 0), (140, 210), (0, 150)],
                [(290, 0), (512, 0), (512, 185), (340, 240)],
                [(0, 330), (185, 270), (240, 512), (0, 512)],
                [(350, 360), (512, 310), (512, 512), (380, 512)],
            ]
            for idx, poly in enumerate(polys):
                col = alt if idx % 2 == 0 else _blend(base, alt, 0.45)
                draw.polygon(poly, fill=col)
            draw.rectangle((0, 244, size, 258), fill=stripe)
        else:
            draw.rectangle((0, 242, size, 268), fill=alt)

    # Apply subtle grain, softer armor seam shading, and fine rivet highlights
    px = img.load()
    for y in range(size):
        for x in range(size):
            r, g, b_ = px[x, y]
            if seam_mask[y][x]:
                px[x, y] = _blend((r, g, b_), seam, 0.52)
            elif rivet_mask[y][x]:
                px[x, y] = _blend((r, g, b_), (245, 248, 252), 0.22)
            else:
                n = ((x * 37 + y * 17 + seed * 11) % 5) - 2
                px[x, y] = (
                    clamp_byte(r + n * 0.7),
                    clamp_byte(g + n * 0.7),
                    clamp_byte(b_ + n * 0.7),
                )

    img.save(out_path, "PNG")


# ---------------------------------------------------------------------------
# Pure-Python software 3D renderer (samples actual generated PNG textures)
# ---------------------------------------------------------------------------

def _look_at_basis(eye: Vec3, target: Vec3, up_hint: Vec3 = (0.0, 1.0, 0.0)) -> Tuple[Vec3, Vec3, Vec3]:
    fwd = v_norm(v_sub(target, eye))
    right = v_norm(v_cross(fwd, up_hint))
    up = v_norm(v_cross(right, fwd))
    return right, up, fwd


def _load_rgb_pixels(path: Path) -> Tuple[int, int, object]:
    img = Image.open(path).convert("RGB")
    return img.width, img.height, img.load()


def render_ship_view(
    builder: FacetedMeshBuilder,
    skin: dict,
    mod_dir: Path,
    width: int,
    height: int,
    eye: Vec3,
    target: Vec3,
    ortho_scale: Optional[float] = None,
    fov_deg: float = 34.0,
    bg_top: Tuple[int, int, int] = (8, 16, 30),
    bg_bot: Tuple[int, int, int] = (18, 32, 56),
    markers: Optional[List[Tuple[Vec3, Tuple[int, int, int], str]]] = None,
    supersample: int = 2,
) -> Image.Image:
    rw, rh = width * supersample, height * supersample
    # Vertical space-gradient background
    img = Image.new("RGB", (rw, rh), bg_top)
    px = img.load()
    for y in range(rh):
        t = y / max(1, rh - 1)
        col = _blend(bg_top, bg_bot, t)
        for x in range(rw):
            px[x, y] = col

    # Subtle radial nebula halo behind ship center
    glow_layer = Image.new("RGB", (rw, rh), (0, 0, 0))
    ec = skin["engine_color"]
    gd = ImageDraw.Draw(glow_layer)
    cx_h, cy_h = rw // 2, rh // 2
    rad_h = min(rw, rh) // 2
    gd.ellipse(
        (cx_h - rad_h, cy_h - int(rad_h * 0.7), cx_h + rad_h, cy_h + int(rad_h * 0.7)),
        fill=(clamp_byte(ec[0] * 26), clamp_byte(ec[1] * 28), clamp_byte(ec[2] * 34)),
    )
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=rad_h * 0.45))
    gpx = glow_layer.load()
    for y in range(rh):
        for x in range(rw):
            br, bg, bb = px[x, y]
            gr, gg, gb = gpx[x, y]
            px[x, y] = (min(255, br + gr), min(255, bg + gg), min(255, bb + gb))

    right, up, fwd = _look_at_basis(eye, target)
    key_dir = v_norm((0.55, 0.72, 0.42))
    rim_dir = v_norm((-0.65, 0.30, -0.70))
    aspect = rw / float(rh)
    tan_half = math.tan(math.radians(fov_deg) * 0.5)

    def project(p: Vec3) -> Optional[Tuple[float, float, float]]:
        rel = v_sub(p, eye)
        x = v_dot(rel, right)
        y = v_dot(rel, up)
        z = v_dot(rel, fwd)
        if ortho_scale is not None:
            sx = (x / (ortho_scale * aspect) * 0.5 + 0.5) * rw
            sy = (-y / ortho_scale * 0.5 + 0.5) * rh
            return (sx, sy, z)
        if z <= 1.0:
            return None
        ndc_x = x / (z * tan_half * aspect)
        ndc_y = y / (z * tan_half)
        return ((ndc_x * 0.5 + 0.5) * rw, (-ndc_y * 0.5 + 0.5) * rh, z)

    tex_p = _load_rgb_pixels(mod_dir / skin["primary_png"])
    tex_a = _load_rgb_pixels(mod_dir / skin["accent_png"])

    def sample_tex(tex_info, u: float, v: float) -> Color3:
        tw, th, tpx = tex_info
        ix = int(u * (tw - 1)) % tw
        iy = int((1.0 - v) * (th - 1)) % th
        r, g, b_ = tpx[ix, iy]
        return (r / 255.0, g / 255.0, b_ / 255.0)

    zbuf = [1e18] * (rw * rh)
    em_overlay = Image.new("RGB", (rw, rh), (0, 0, 0))
    empx = em_overlay.load()

    dark_col = skin["dark_color"]
    can_col = skin["canopy_color"]
    can_emit = skin["canopy_emit"]
    eng_col = skin["engine_color"]
    nav_col = skin["nav_color"]
    metal_s = skin["metal_scale"]
    smooth_b = skin["smooth_base"]

    for mat in MATERIAL_NAMES:
        is_tex = mat in ("hull_primary", "hull_accent")
        is_emit = mat in ("engine_core", "nav_lights")
        for p0, p1, p2, n, uv0, uv1, uv2 in builder.tris[mat]:
            # Backface cull in world space against camera ray
            fc = v_avg([p0, p1, p2])
            view_dir = fwd if ortho_scale is not None else v_norm(v_sub(fc, eye))
            if v_dot(n, view_dir) >= 0.0:
                continue

            q0, q1, q2 = project(p0), project(p1), project(p2)
            if q0 is None or q1 is None or q2 is None:
                continue

            x0, y0, z0 = q0
            x1, y1, z1 = q1
            x2, y2, z2 = q2
            denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(denom) < 1e-3:
                continue

            min_x = max(0, int(math.floor(min(x0, x1, x2))))
            max_x = min(rw - 1, int(math.ceil(max(x0, x1, x2))))
            min_y = max(0, int(math.floor(min(y0, y1, y2))))
            max_y = min(rh - 1, int(math.ceil(max(y0, y1, y2))))
            if min_x > max_x or min_y > max_y:
                continue

            # Per-triangle lighting terms (flat shaded like faceted aerospace plating)
            v_to_eye = v_scale(view_dir, -1.0)
            ndotl = max(0.0, v_dot(n, key_dir))
            hemi = 0.24 + 0.14 * (n[1] * 0.5 + 0.5)
            rim = math.pow(max(0.0, 1.0 - max(0.0, v_dot(n, v_to_eye))), 2.6) * max(0.0, v_dot(n, rim_dir) + 0.45)
            half_k = v_norm(v_add(key_dir, v_to_eye))
            spec_pow = 10.0 + smooth_b * 52.0
            spec = math.pow(max(0.0, v_dot(n, half_k)), spec_pow) * (0.28 + 0.55 * metal_s)
            if mat == "canopy":
                spec = math.pow(max(0.0, v_dot(n, half_k)), 72.0) * 0.95
            elif mat == "hull_dark":
                spec = math.pow(max(0.0, v_dot(n, half_k)), 22.0) * 0.25

            lit = hemi + ndotl * 0.85
            inv_d = 1.0 / denom
            tex_ref = tex_p if mat == "hull_primary" else tex_a

            for sy in range(min_y, max_y + 1):
                py_f = sy + 0.5
                row_off = sy * rw
                for sx in range(min_x, max_x + 1):
                    px_f = sx + 0.5
                    w0 = ((y1 - y2) * (px_f - x2) + (x2 - x1) * (py_f - y2)) * inv_d
                    w1 = ((y2 - y0) * (px_f - x2) + (x0 - x2) * (py_f - y2)) * inv_d
                    w2 = 1.0 - w0 - w1
                    if w0 < -1e-4 or w1 < -1e-4 or w2 < -1e-4:
                        continue
                    z = w0 * z0 + w1 * z1 + w2 * z2
                    idx = row_off + sx
                    if z >= zbuf[idx]:
                        continue
                    zbuf[idx] = z

                    if is_emit:
                        ec_ = eng_col if mat == "engine_core" else nav_col
                        col = (clamp_byte(ec_[0] * 255), clamp_byte(ec_[1] * 255), clamp_byte(ec_[2] * 255))
                        px[sx, sy] = col
                        empx[sx, sy] = col
                        continue

                    if is_tex:
                        u = w0 * uv0[0] + w1 * uv1[0] + w2 * uv2[0]
                        v = w0 * uv0[1] + w1 * uv1[1] + w2 * uv2[1]
                        alb = sample_tex(tex_ref, u, v)
                    elif mat == "hull_dark":
                        alb = dark_col
                    else:
                        alb = can_col

                    rr = alb[0] * lit + spec * (0.85 + 0.15 * alb[0]) + rim * 0.22
                    gg = alb[1] * lit + spec * (0.88 + 0.12 * alb[1]) + rim * 0.28
                    bb = alb[2] * lit + spec * (0.94 + 0.06 * alb[2]) + rim * 0.36
                    if mat == "canopy":
                        rr += can_emit[0] * 0.5
                        gg += can_emit[1] * 0.5
                        bb += can_emit[2] * 0.5
                    px[sx, sy] = (
                        clamp_byte(rr * 255.0),
                        clamp_byte(gg * 255.0),
                        clamp_byte(bb * 255.0),
                    )

    # Add bloom halo for engine_core & nav_lights
    bloom = em_overlay.filter(ImageFilter.GaussianBlur(radius=4.5 * supersample))
    bpx = bloom.load()
    for y in range(rh):
        for x in range(rw):
            br, bg, bb = bpx[x, y]
            if br or bg or bb:
                cr, cg, cb = px[x, y]
                px[x, y] = (
                    min(255, cr + int(br * 1.15)),
                    min(255, cg + int(bg * 1.15)),
                    min(255, cb + int(bb * 1.15)),
                )

    out = img.resize((width, height), Image.Resampling.LANCZOS)

    if markers:
        draw = ImageDraw.Draw(out)
        font = ImageFont.load_default()
        for p, mcol, label in markers:
            qp = project(p)
            if qp is None:
                continue
            mx, my = int(round(qp[0] / supersample)), int(round(qp[1] / supersample))
            r = 5
            draw.ellipse((mx - r, my - r, mx + r, my + r), outline=mcol, width=2)
            draw.line((mx - r - 3, my, mx + r + 3, my), fill=mcol, width=1)
            draw.line((mx, my - r - 3, mx, my + r + 3), fill=mcol, width=1)
            if label:
                draw.text((mx + 8, my - 6), label, fill=mcol, font=font)

    return out


def generate_renders(builder: FacetedMeshBuilder, mod_dir: Path, sheet_path: Optional[Path]) -> None:
    std_skin = SKIN_SPECS[0]

    # 1. Shop icon (exact 180 x 88 PNG)
    icon_img = render_ship_view(
        builder,
        std_skin,
        mod_dir,
        width=180,
        height=88,
        eye=(800.0, 410.0, 1020.0),
        target=(0.0, 12.0, -40.0),
        fov_deg=35.0,
        bg_top=(7, 16, 30),
        bg_bot=(16, 36, 64),
        supersample=2,
    )
    # Subtle tech corner frame like GoF2 icons
    idraw = ImageDraw.Draw(icon_img)
    idraw.rectangle((0, 0, 179, 87), outline=(64, 132, 198), width=1)
    idraw.line((0, 12, 0, 0, 12, 0), fill=(120, 200, 255), width=2)
    idraw.line((167, 87, 179, 87, 179, 75), fill=(120, 200, 255), width=2)
    (mod_dir / "icons").mkdir(parents=True, exist_ok=True)
    icon_img.save(mod_dir / "icons" / "starlance.png", "PNG")

    # 2. Mods browser preview banner (exact 640 x 360 PNG, 16:9)
    preview = Image.new("RGB", (640, 360), (8, 14, 24))
    hero = render_ship_view(
        builder,
        std_skin,
        mod_dir,
        width=640,
        height=242,
        eye=(880.0, 440.0, 1140.0),
        target=(0.0, 15.0, -40.0),
        fov_deg=34.0,
        bg_top=(6, 12, 24),
        bg_bot=(18, 34, 60),
        supersample=2,
    )
    preview.paste(hero, (0, 0))
    pd = ImageDraw.Draw(preview)
    font = ImageFont.load_default()
    pd.text((14, 12), "STARLANCE MK. IV", fill=(235, 245, 255), font=font)
    pd.text((14, 26), "Custom GLB Fighter + 6 Selectable Hull Skins", fill=(126, 186, 238), font=font)

    # Bottom strip: all 6 color skins side by side
    sw = 640 // 6
    for i, sk in enumerate(SKIN_SPECS):
        thumb = render_ship_view(
            builder,
            sk,
            mod_dir,
            width=sw - 2,
            height=96,
            eye=(1180.0, 620.0, 1460.0),
            target=(0.0, 12.0, -25.0),
            fov_deg=35.0,
            bg_top=(10, 16, 28),
            bg_bot=(20, 30, 46),
            supersample=2,
        )
        x = i * sw + 1
        preview.paste(thumb, (x, 244))
        pd.rectangle((x, 244, x + sw - 3, 358), outline=(56, 86, 120), width=1)
        pd.text((x + 4, 344), sk["label"].split()[0], fill=(210, 224, 240), font=font)

    preview.save(mod_dir / "preview.png", "PNG")

    # 3. Verification sheet (strictly outside the git repo!)
    if sheet_path is not None:
        sheet_path.parent.mkdir(parents=True, exist_ok=True)
        W, H = 1280, 960
        sheet = Image.new("RGB", (W, H), (10, 14, 22))
        sd = ImageDraw.Draw(sheet)

        mount_markers = (
            [(p, (255, 90, 80), f"P{i+1}") for i, p in enumerate(PRIMARY_MOUNTS)]
            + [(p, (255, 220, 60), f"S{i+1}") for i, p in enumerate(SECONDARY_MOUNTS)]
            + [(p, (70, 220, 255), f"E{i+1}") for i, p in enumerate(EXHAUST_MOUNTS)]
        )

        views = [
            ("3/4 Hero + Mounts", (880.0, 460.0, 1160.0), (0.0, 10.0, -30.0), None, mount_markers),
            ("Top Orthographic", (0.0, 1400.0, 1.0), (0.0, 0.0, 0.0), 600.0, mount_markers),
            ("Side Orthographic", (1400.0, 20.0, 0.0), (0.0, 20.0, 0.0), 340.0, mount_markers),
            ("Rear 3/4 + Exhausts", (-640.0, 250.0, -1080.0), (0.0, 10.0, -240.0), None, mount_markers),
        ]
        vw, vh = 620, 280
        for idx, (title, eye, tgt, ortho, mks) in enumerate(views):
            col_i = idx % 2
            row_i = idx // 2
            x = 14 + col_i * (vw + 12)
            y = 14 + row_i * (vh + 12)
            img_v = render_ship_view(
                builder,
                std_skin,
                mod_dir,
                width=vw,
                height=vh,
                eye=eye,
                target=tgt,
                ortho_scale=ortho,
                fov_deg=34.0,
                markers=mks,
                supersample=2,
            )
            sheet.paste(img_v, (x, y))
            sd.rectangle((x, y, x + vw - 1, y + vh - 1), outline=(72, 102, 138), width=1)
            sd.text((x + 10, y + 8), title, fill=(230, 240, 255), font=font)

        # Bottom band: all 6 skins 2 rows x 3 columns
        sw2, sh2 = 408, 160
        for idx, sk in enumerate(SKIN_SPECS):
            col_i = idx % 3
            row_i = idx // 3
            x = 14 + col_i * (sw2 + 14)
            y = 608 + row_i * (sh2 + 14)
            sk_img = render_ship_view(
                builder,
                sk,
                mod_dir,
                width=sw2,
                height=sh2,
                eye=(840.0, 420.0, 1100.0),
                target=(0.0, 10.0, -30.0),
                fov_deg=34.0,
                bg_top=(8, 14, 26),
                bg_bot=(18, 30, 50),
                supersample=2,
            )
            sheet.paste(sk_img, (x, y))
            sd.rectangle((x, y, x + sw2 - 1, y + sh2 - 1), outline=(72, 102, 138), width=1)
            sd.text((x + 10, y + 8), f"Skin {idx+1}: {sk['label']} ({sk['id']})", fill=(235, 242, 250), font=font)

        sheet.save(sheet_path, "PNG")
        print(f"Wrote verification sheet: {sheet_path}")


# ---------------------------------------------------------------------------
# Strict GLB + mod JSON + PNG validator
# ---------------------------------------------------------------------------

def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(f"VALIDATION FAILED: {msg}")


def validate_glb(path: Path) -> None:
    raw = path.read_bytes()
    _assert(len(raw) >= 28, "GLB smaller than 28 bytes")
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    _assert(magic == 0x46546C67, f"bad GLB magic: {hex(magic)}")
    _assert(version == 2, f"expected glTF version 2, got {version}")
    _assert(total_len == len(raw), f"GLB header length {total_len} != file length {len(raw)}")

    jlen, jtype = struct.unpack_from("<II", raw, 12)
    _assert(jtype == 0x4E4F534A, "first chunk is not JSON")
    _assert(jlen % 4 == 0, "JSON chunk not 4-byte aligned")
    jend = 20 + jlen
    gltf = json.loads(raw[20:jend].decode("utf-8"))

    blen, btype = struct.unpack_from("<II", raw, jend)
    _assert(btype == 0x004E4942, "second chunk is not BIN")
    _assert(blen % 4 == 0, "BIN chunk not 4-byte aligned")
    _assert(jend + 8 + blen == len(raw), "BIN chunk does not end at EOF")
    bin_data = raw[jend + 8 : jend + 8 + blen]

    _assert(gltf.get("scene") == 0, "missing default scene 0")
    _assert(len(gltf.get("scenes", [])) == 1, "expected 1 scene")
    _assert(len(gltf.get("buffers", [])) == 1 and "uri" not in gltf["buffers"][0], "expected single embedded buffer")
    _assert(gltf["buffers"][0]["byteLength"] == blen, "buffer byteLength mismatch")

    mat_names = [m["name"] for m in gltf.get("materials", [])]
    _assert(mat_names == MATERIAL_NAMES, f"material names {mat_names} != {MATERIAL_NAMES}")

    # Check non-overlapping material names
    for a in mat_names:
        for b_ in mat_names:
            if a != b_:
                _assert(a.lower() not in b_.lower(), f"material substring collision: {a!r} in {b_!r}")

    _assert("images" not in gltf, "GLB should not embed images")

    bvs = gltf["bufferViews"]
    accs = gltf["accessors"]
    prims = gltf["meshes"][0]["primitives"]
    _assert(len(prims) == len(MATERIAL_NAMES), "expected one primitive per material")

    global_min = [1e9, 1e9, 1e9]
    global_max = [-1e9, -1e9, -1e9]
    tri_total = 0

    for prim in prims:
        attrs = prim["attributes"]
        ap = accs[attrs["POSITION"]]
        an = accs[attrs["NORMAL"]]
        au = accs[attrs["TEXCOORD_0"]]
        ai = accs[prim["indices"]]

        _assert("min" in ap and "max" in ap, "POSITION accessor missing min/max")
        count = ap["count"]
        _assert(an["count"] == count and au["count"] == count and ai["count"] == count, "accessor count mismatch")
        _assert(count % 3 == 0, "index count not divisible by 3")
        tri_total += count // 3

        bp = bvs[ap["bufferView"]]
        bn = bvs[an["bufferView"]]
        bu = bvs[au["bufferView"]]
        bi = bvs[ai["bufferView"]]
        for bv in (bp, bn, bu, bi):
            _assert(bv["byteOffset"] % 4 == 0, "bufferView byteOffset not 4-byte aligned")

        p_vals = [struct.unpack_from("<3f", bin_data, bp["byteOffset"] + i * 12) for i in range(count)]
        n_vals = [struct.unpack_from("<3f", bin_data, bn["byteOffset"] + i * 12) for i in range(count)]
        u_vals = [struct.unpack_from("<2f", bin_data, bu["byteOffset"] + i * 8) for i in range(count)]
        i_vals = [struct.unpack_from("<I", bin_data, bi["byteOffset"] + i * 4)[0] for i in range(count)]

        comp_min = [min(p[k] for p in p_vals) for k in range(3)]
        comp_max = [max(p[k] for p in p_vals) for k in range(3)]
        for k in range(3):
            _assert(abs(comp_min[k] - ap["min"][k]) < 1e-2, f"accessor min[{k}] mismatch")
            _assert(abs(comp_max[k] - ap["max"][k]) < 1e-2, f"accessor max[{k}] mismatch")
            global_min[k] = min(global_min[k], comp_min[k])
            global_max[k] = max(global_max[k], comp_max[k])

        for p in p_vals:
            for c in p:
                _assert(math.isfinite(c), "non-finite vertex position")
        for n in n_vals:
            ln = v_len(n)
            _assert(math.isfinite(ln) and abs(ln - 1.0) < 1e-3, f"non-unit normal length {ln}")
        for uv in u_vals:
            _assert(0.0 - 1e-5 <= uv[0] <= 1.0 + 1e-5 and 0.0 - 1e-5 <= uv[1] <= 1.0 + 1e-5, f"UV out of range: {uv}")

        for t in range(0, count, 3):
            p0, p1, p2 = p_vals[i_vals[t]], p_vals[i_vals[t + 1]], p_vals[i_vals[t + 2]]
            face_n = v_cross(v_sub(p1, p0), v_sub(p2, p0))
            _assert(v_len(face_n) > 1e-4, "degenerate triangle detected")
            _assert(v_dot(v_norm(face_n), n_vals[i_vals[t]]) > 0.99, "triangle winding disagrees with normal")

    size_x = global_max[0] - global_min[0]
    size_y = global_max[1] - global_min[1]
    size_z = global_max[2] - global_min[2]
    _assert(abs(size_z - 1000.0) < 0.05, f"expected Z length 1000.0, got {size_z}")
    _assert(abs(global_max[0] + global_min[0]) < 0.05, f"hull not symmetric across X=0: {global_min[0]}..{global_max[0]}")
    print(
        f"GLB OK: {len(raw):,} bytes, {tri_total} tris, "
        f"bounds X[{global_min[0]:.1f}..{global_max[0]:.1f}] "
        f"Y[{global_min[1]:.1f}..{global_max[1]:.1f}] "
        f"Z[{global_min[2]:.1f}..{global_max[2]:.1f}] "
        f"(L={size_z:.2f}, W={size_x:.2f}, H={size_y:.2f})"
    )


def _check_rgb01(val, ctx: str) -> None:
    _assert(isinstance(val, list) and len(val) == 3, f"{ctx} must be [r, g, b]")
    for c in val:
        _assert(isinstance(c, (int, float)) and 0.0 <= c <= 1.0, f"{ctx} component out of [0,1]: {c}")


def _check_png(path: Path, expected_size: Tuple[int, int], ctx: str) -> None:
    _assert(path.is_file(), f"{ctx}: missing file {path}")
    with Image.open(path) as im:
        _assert(im.format == "PNG", f"{ctx}: expected PNG, got {im.format}")
        _assert(im.size == expected_size, f"{ctx}: expected size {expected_size}, got {im.size}")


def validate_mod_json(mod_dir: Path) -> None:
    mod_json = json.loads((mod_dir / "mod.json").read_text(encoding="utf-8"))
    for k in mod_json:
        _assert(k in MOD_FIELDS, f"mod.json unknown field: {k}")
    _check_png(mod_dir / mod_json["preview"], (640, 360), "mod.json preview")

    ships = json.loads((mod_dir / "ships.json").read_text(encoding="utf-8"))
    _assert(isinstance(ships, list) and len(ships) == 1, "ships.json must contain 1 ship entry")
    ship = ships[0]
    for k in ship:
        _assert(k in SHIP_FIELDS, f"ships.json unknown field: {k}")

    _assert((mod_dir / ship["model"]).is_file(), "ships.json model missing")
    _check_png(mod_dir / ship["icon"], (180, 88), "ships.json icon")
    _check_rgb01(ship["engineGlowColor"], "engineGlowColor")

    base_mats = ship["materials"]
    base_mat_names = [m["material"] for m in base_mats]
    _assert(base_mat_names == MATERIAL_NAMES, f"ships.json materials {base_mat_names} != {MATERIAL_NAMES}")

    tex_fields = ("diffuse", "normal", "metallicSmoothness", "specularGlossiness", "emission")
    for m in base_mats:
        for tf in tex_fields:
            if tf in m:
                _check_png(mod_dir / m[tf], (TEX_SIZE, TEX_SIZE), f"material {m['material']}.{tf}")
        if "color" in m:
            _check_rgb01(m["color"], f"material {m['material']}.color")
        if "emissionColor" in m:
            _check_rgb01(m["emissionColor"], f"material {m['material']}.emissionColor")

    skins = ship["skins"]
    _assert(len(skins) == 5, f"expected 5 selectable skins (+ Standard = 6), got {len(skins)}")
    seen_ids = set()
    for sk in skins:
        for k in sk:
            _assert(k in SKIN_FIELDS, f"skin unknown field: {k}")
        sid = sk["id"]
        _assert(sid != "none" and sid not in seen_ids, f"invalid/duplicate skin id: {sid}")
        seen_ids.add(sid)
        _assert("engineColor" not in sk, f"skin {sid} should omit engineColor (kit-only)")
        for sm in sk["materials"]:
            for k in sm:
                _assert(k in SKIN_MATERIAL_FIELDS, f"skin {sid} material unknown field: {k}")
            needle = sm["material"].lower()
            matches = [n for n in base_mat_names if needle in n.lower()]
            _assert(len(matches) == 1, f"skin {sid} material {needle!r} matched {matches}")
            for tf in tex_fields:
                if tf in sm:
                    _check_png(mod_dir / sm[tf], (TEX_SIZE, TEX_SIZE), f"skin {sid} {sm['material']}.{tf}")
            if "color" in sm:
                _check_rgb01(sm["color"], f"skin {sid} {sm['material']}.color")
            if "emissionColor" in sm:
                _check_rgb01(sm["emissionColor"], f"skin {sid} {sm['material']}.emissionColor")

    print(f"JSON & PNG OK: {len(base_mats)} materials, {len(skins)} skins (+ Standard = {len(skins)+1}), 0 unknown fields")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and validate the Starlance Mk. IV mod assets.")
    parser.add_argument("--validate", action="store_true", help="Run strict GLB, JSON, and PNG validation.")
    parser.add_argument("--no-sheet", action="store_true", help="Skip generating the external verification sheet.")
    parser.add_argument("--sheet", type=Path, default=DEFAULT_SHEET, help="Output path for the verification sheet PNG.")
    args = parser.parse_args()

    tex_dir = MOD_DIR / "textures"
    models_dir = MOD_DIR / "models"
    tex_dir.mkdir(parents=True, exist_ok=True)
    models_dir.mkdir(parents=True, exist_ok=True)

    print("Building Starlance Mk. IV geometry...")
    builder = build_starlance_geometry()
    glb_path = models_dir / "starlance.glb"
    export_glb(builder, glb_path)

    print("Generating 512x512 procedural PBR maps and 6 hull skins...")
    height, seam_mask, rivet_mask = _build_panel_height_map(TEX_SIZE)
    generate_shared_maps(tex_dir, height, seam_mask, rivet_mask)
    for idx, sk in enumerate(SKIN_SPECS):
        generate_skin_texture(
            MOD_DIR / sk["primary_png"],
            sk["primary_base"],
            sk["primary_alt"],
            sk["primary_stripe"],
            sk["primary_seam"],
            sk["pattern"],
            is_accent=False,
            seam_mask=seam_mask,
            rivet_mask=rivet_mask,
            seed=100 + idx * 17,
        )
        generate_skin_texture(
            MOD_DIR / sk["accent_png"],
            sk["accent_base"],
            sk["accent_alt"],
            sk["accent_stripe"],
            sk["accent_seam"],
            sk["pattern"],
            is_accent=True,
            seam_mask=seam_mask,
            rivet_mask=rivet_mask,
            seed=300 + idx * 19,
        )

    print("Rendering shop icon, Mods browser preview, and verification sheet...")
    generate_renders(builder, MOD_DIR, None if args.no_sheet else args.sheet)

    if args.validate:
        print("Validating GLB, JSON schemas, material names, and PNG dimensions...")
        validate_glb(glb_path)
        validate_mod_json(MOD_DIR)

    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
