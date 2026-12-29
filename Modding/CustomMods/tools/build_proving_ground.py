#!/usr/bin/env python3
"""Procedural SDF + Surface Nets hollow cavern asteroid & Proving Ground generator/validator.

Pure Python 3 stdlib + Pillow (PIL). Builds Modding/CustomMods/everspace_proving_ground/:
  - models/cavern_titan.glb       (4.2 km hollow planetoid: cathedral atrium, 4 flared portals + skylight)
  - models/cavern_bore.glb        (3.1 km monolith: S-curved bore tunnel, breach chamber, side shaft)
  - models/cavern_arch.glb        (2.5 km shattered twin-bridge arch with crystal grotto)
  - textures/*.png                (rock PBR maps, portal ring, sun, planet disc, star-map sphere)
  - sky/proving_nebula.png        (2048x1024 seamless equirectangular panorama)
  - preview.png                   (640x360 Mods browser banner)
  - cards/proving_ground.png      (290x448 Start New Game campaign card)
  - Verification sheet saved outside git via --sheet PATH

Usage:
  python3 Modding/CustomMods/tools/build_proving_ground.py --validate
"""

from __future__ import annotations

import argparse
import json
import math
import random
import struct
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

Vec2 = Tuple[float, float]
Vec3 = Tuple[float, float, float]
Color3 = Tuple[float, float, float]

SCRIPT_DIR = Path(__file__).resolve().parent
MOD_DIR = SCRIPT_DIR.parent / "everspace_proving_ground"
DEFAULT_SHEET = Path(
    "/home/antigravity/.gemini/jetski/brain/"
    "v1/default/jetski_remote_agents_3p_devbox/"
    "ba8b33a3-69b1-4221-82f7-86ed42e3b65e/scratch/proving_ground_caverns_sheet.png"
)

# Mutually non-overlapping material names (ModShips/ModCrates substring matching)
ROCK_MAT = "cavern_rock"
CRYSTAL_CYAN_MAT = "cavern_crystal_cyan"
CRYSTAL_AMBER_MAT = "cavern_crystal_amber"
PORTAL_GLOW_MAT = "portal_guide_glow"
ALL_MATERIALS = [ROCK_MAT, CRYSTAL_CYAN_MAT, CRYSTAL_AMBER_MAT, PORTAL_GLOW_MAT]

# Exact allowed JSON sets from ModWorld.cs, ModWorldOrbits.cs, ModCampaigns.cs
MOD_FIELDS = {
    "id", "name", "version", "author", "description", "preview", "credits",
    "dependencies", "tag", "multiplayerIgnore", "multipleSecondaryMounts",
}
SYSTEM_FIELDS = {
    "id", "override", "name", "race", "security", "visible", "position", "sky",
    "gates", "gateStation", "spaceMusic", "stationMusic", "battleMusic",
    "sunTexture", "sunColor", "skybox", "available", "traffic", "locals",
    "raiders", "jumpgate", "pirateHeld", "pirateHideout", "noKhador", "asteroids",
}
STATION_FIELDS = {
    "id", "override", "name", "system", "techLevel", "planet", "looksLike",
    "music", "model", "modelSize", "modelYaw", "modelCentre", "materials",
    "collision", "volumes", "interior", "planetTexture", "mapTexture",
    "mapRing", "mapPlace", "orbit", "hangar", "bar", "mobile", "subtitle",
    "description", "life", "planetSphere", "spaceMusic", "battleMusic",
    "facility", "race",
}
ORBIT_FIELDS = {
    "station", "jumpgate", "jumpgatePosition", "arrival", "asteroids", "fog",
    "sun", "planet", "pads", "externalDocks", "pirateHeld", "skyRotation",
    "skybox", "light2", "ambient", "wrecks", "hazards", "containers", "lanes",
    "level", "ambience", "gasClouds", "locals", "raiders", "storm", "minefields",
    "acidSacks", "props", "propMaterials", "dockRange",
}
PROP_FIELDS = {"model", "at", "rotation", "size", "collision"}
CAMPAIGN_FIELDS = {
    "name", "description", "image", "imageHover", "showTitle", "startStation",
    "startShip", "credits", "equipment", "cargo", "standing", "quest", "galaxy",
    "items", "ships", "trafficShips", "flightStyle", "raceStanding", "economy",
    "medals",
}


# ---------------------------------------------------------------------------
# Vector & SDF math helpers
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
    return (0.0, 1.0, 0.0) if l < 1e-12 else (a[0] / l, a[1] / l, a[2] / l)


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


def _blend(c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float) -> Tuple[int, int, int]:
    t = clamp01(t)
    return (
        clamp_byte(c1[0] + (c2[0] - c1[0]) * t),
        clamp_byte(c1[1] + (c2[1] - c1[1]) * t),
        clamp_byte(c1[2] + (c2[2] - c1[2]) * t),
    )


def smin(a: float, b: float, k: float) -> float:
    h = max(k - abs(a - b), 0.0) / k
    return min(a, b) - h * h * k * 0.25


def smax(a: float, b: float, k: float) -> float:
    return -smin(-a, -b, k)


def rock_noise(x: float, y: float, z: float, s: float = 0.00011) -> float:
    """Deterministic smooth 3D trigonometric rock displacement (fast in pure Python)."""
    nx, ny, nz = x * s, y * s, z * s
    v = (
        math.sin(nx * 1.13 + math.cos(ny * 0.91 + 0.7)) * 0.48
        + math.sin(ny * 1.37 + math.cos(nz * 1.07 + 1.9)) * 0.36
        + math.sin(nz * 1.29 + math.cos(nx * 1.19 + 3.1)) * 0.32
        + math.sin(nx * 2.41 - nz * 2.13 + ny * 0.87) * 0.22
        + math.cos(ny * 2.83 + nx * 1.91 - nz * 2.31) * 0.14
    )
    return v


def ellipsoid_sdf(x: float, y: float, z: float, rx: float, ry: float, rz: float) -> float:
    px, py, pz = x / rx, y / ry, z / rz
    k0 = math.sqrt(px * px + py * py + pz * pz)
    if k0 < 1e-8:
        return -min(rx, ry, rz)
    px2, py2, pz2 = px / rx, py / ry, pz / rz
    k1 = math.sqrt(px2 * px2 + py2 * py2 + pz2 * pz2)
    return k0 * (k0 - 1.0) / max(k1, 1e-8)


def capsule_sdf(px: float, py: float, pz: float, ax: float, ay: float, az: float,
                bx: float, by: float, bz: float, ra: float, rb: float) -> float:
    """Signed distance to a tapered capsule (< 0 inside, > 0 outside)."""
    abx, aby, abz = bx - ax, by - ay, bz - az
    apx, apy, apz = px - ax, py - ay, pz - az
    ab2 = abx * abx + aby * aby + abz * abz
    t = 0.0 if ab2 < 1e-6 else clamp01((apx * abx + apy * aby + apz * abz) / ab2)
    cx, cy, cz = ax + abx * t, ay + aby * t, az + abz * t
    r = ra + (rb - ra) * t
    dx, dy, dz = px - cx, py - cy, pz - cz
    return math.sqrt(dx * dx + dy * dy + dz * dz) - r


# ---------------------------------------------------------------------------
# Three Hollow Cavern Asteroid SDF Definitions (game units; <0 solid rock, >0 open air)
# ---------------------------------------------------------------------------

def sdf_titan(x: float, y: float, z: float) -> float:
    """The Titan Hollow (target largest extent 84,000 units = 4.2 km).

    Central cathedral atrium + 2 off-center diagonal columns + 4 flared cardinal
    horizontal tunnels + 1 dorsal skylight shaft.
    """
    n = rock_noise(x, y, z, 0.000095) * 3200.0
    ridge = (1.0 - abs(rock_noise(x + 1700.0, y - 900.0, z + 400.0, 0.00022))) * 2200.0
    outer = ellipsoid_sdf(x, y, z, 37500.0, 26500.0, 37500.0) + n - ridge * 0.65

    # Central cathedral atrium (slightly oblate dome)
    atrium = ellipsoid_sdf(x, y - 400.0, z, 19200.0, 14600.0, 19200.0)
    # 4 wide flared horizontal tunnels (+Z, -Z, +X, -X)
    t_pz = capsule_sdf(x, y, z, 0.0, 0.0, 12000.0, 0.0, 0.0, 44000.0, 6800.0, 9500.0)
    t_nz = capsule_sdf(x, y, z, 0.0, 0.0, -12000.0, 0.0, 0.0, -44000.0, 6800.0, 9500.0)
    t_px = capsule_sdf(x, y, z, 12000.0, 0.0, 0.0, 44000.0, 0.0, 0.0, 6800.0, 9500.0)
    t_nx = capsule_sdf(x, y, z, -12000.0, 0.0, 0.0, -44000.0, 0.0, 0.0, 6800.0, 9500.0)
    # Dorsal skylight shaft along +Y
    t_py = capsule_sdf(x, y, z, 0.0, 7000.0, 0.0, 0.0, 32000.0, 0.0, 6200.0, 8400.0)

    cavity = smin(atrium, smin(t_pz, t_nz, 2200.0), 2600.0)
    cavity = smin(cavity, smin(t_px, t_nx, 2200.0), 2600.0)
    cavity = smin(cavity, t_py, 2200.0)
    # Subtle crag texture inside cavern walls (bounded so centerlines remain wide open)
    cavity += rock_noise(x + 900.0, y - 500.0, z + 300.0, 0.00018) * 1100.0

    # Subtract cavity from rock (<0 solid, >0 open air)
    d = smax(outer, -cavity, 1400.0)

    # Two sculpted free-standing diagonal support columns inside the atrium (clear of dead center & all tunnels/triggers!)
    col1 = capsule_sdf(x, y, z, 8800.0, -16000.0, 8800.0, 8800.0, 16000.0, 8800.0, 1900.0, 1900.0)
    col2 = capsule_sdf(x, y, z, -8800.0, -16000.0, -8800.0, -8800.0, 16000.0, -8800.0, 1900.0, 1900.0)
    waist = 1.0 - 0.18 * math.exp(-(y * y) / (6000.0 * 6000.0))
    col1 += 450.0 * (1.0 - waist)
    col2 += 450.0 * (1.0 - waist)
    d = smin(d, min(col1, col2), 850.0)
    return d


def sdf_bore(x: float, y: float, z: float) -> float:
    """Borehole Monolith (target largest extent 62,000 units = 3.1 km).

    Elongated monolith pierced by a sweeping sinusoidal S-curved mega-tunnel
    opening into a central breach chamber with a lateral +X shaft.
    """
    n = rock_noise(x, y, z, 0.00013) * 2400.0
    ridge = (1.0 - abs(rock_noise(x - 1100.0, y + 700.0, z - 300.0, 0.00028))) * 1700.0
    outer = ellipsoid_sdf(x, y, z, 19800.0, 18200.0, 28600.0) + n - ridge * 0.65

    # Central breach chamber
    chamber = ellipsoid_sdf(x, y, z, 10800.0, 9600.0, 11400.0)

    # Sweeping S-curve tunnel along Z from -34000 to +34000
    pts = []
    for k in range(11):
        t = -1.0 + 2.0 * k / 10.0
        zz = t * 33000.0
        xx = math.sin(t * math.pi) * 3200.0
        yy = math.sin(t * math.pi * 0.5) * 1600.0
        rr = 5900.0 + (2200.0 if abs(t) > 0.78 else 0.0)
        pts.append((xx, yy, zz, rr))
    tunnel = 1e9
    for i in range(len(pts) - 1):
        ax, ay, az, ra = pts[i]
        bx, by, bz, rb = pts[i + 1]
        tunnel = min(tunnel, capsule_sdf(x, y, z, ax, ay, az, bx, by, bz, ra, rb))

    # Lateral +X exit shaft
    side_x = capsule_sdf(x, y, z, 4000.0, 0.0, 0.0, 25000.0, 600.0, 0.0, 5600.0, 7400.0)

    cavity = smin(chamber, tunnel, 1800.0)
    cavity = smin(cavity, side_x, 1800.0)
    cavity += rock_noise(x - 400.0, y + 600.0, z, 0.00022) * 800.0
    return smax(outer, -cavity, 1100.0)


def sdf_arch(x: float, y: float, z: float) -> float:
    """Shattered Arch (target largest extent 50,000 units = 2.5 km).

    Twin-bridge asteroid grotto pierced by two wide intersecting fly-through arches.
    """
    n = rock_noise(x, y, z, 0.00015) * 2000.0
    ridge = (1.0 - abs(rock_noise(x + 800.0, y - 400.0, z + 1300.0, 0.00032))) * 1500.0
    outer = ellipsoid_sdf(x, y, z, 22400.0, 17400.0, 21400.0) + n - ridge * 0.65

    # Open central grotto
    grotto = ellipsoid_sdf(x, y - 500.0, z, 11000.0, 9600.0, 11000.0)
    # Two intersecting wide fly-through arches
    arch_z = capsule_sdf(x, y, z, 0.0, 0.0, -27000.0, 0.0, 0.0, 27000.0, 7800.0, 7800.0)
    arch_x = capsule_sdf(x, y, z, -28000.0, 400.0, 0.0, 28000.0, 400.0, 0.0, 7400.0, 7400.0)
    # Dramatic open skylight notch on top
    top_cut = capsule_sdf(x, y, z, 0.0, 4000.0, 0.0, 0.0, 23000.0, 0.0, 5800.0, 8200.0)

    cavity = smin(grotto, smin(arch_z, arch_x, 1800.0), 1800.0)
    cavity = smin(cavity, top_cut, 1600.0)
    cavity += rock_noise(x + 200.0, y, z - 700.0, 0.00024) * 650.0
    return smax(outer, -cavity, 1000.0)


def sdf_gradient(sdf: Callable[[float, float, float], float], x: float, y: float, z: float, eps: float = 250.0) -> Vec3:
    gx = sdf(x + eps, y, z) - sdf(x - eps, y, z)
    gy = sdf(x, y + eps, z) - sdf(x, y - eps, z)
    gz = sdf(x, y, z + eps) - sdf(x, y, z - eps)
    return v_norm((gx, gy, gz))


# ---------------------------------------------------------------------------
# Naive Surface Nets isosurface extractor + smoothing + SDF-oriented winding
# ---------------------------------------------------------------------------

def _box_uv(p: Vec3, n: Vec3, half_ext: float) -> Vec2:
    ax, ay, az = abs(n[0]), abs(n[1]), abs(n[2])
    span = half_ext * 2.0
    if ay >= ax and ay >= az:
        u = (p[0] + half_ext) / span
        v = (p[2] + half_ext) / span
    elif ax >= az:
        u = (p[2] + half_ext) / span
        v = (p[1] + half_ext) / span
    else:
        u = (p[0] + half_ext) / span
        v = (p[1] + half_ext) / span
    return (clamp01(u), clamp01(v))


def extract_surface_nets(
    sdf: Callable[[float, float, float], float],
    bounds_min: Vec3,
    bounds_max: Vec3,
    dims: Tuple[int, int, int],
    smooth_weight: float = 0.28,
) -> Tuple[List[Vec3], List[Tuple[int, int, int]]]:
    """Extract a watertight triangle mesh from a 3D SDF via Naive Surface Nets.

    Triangles are oriented strictly so face normals point in the direction of
    +grad(sdf) (from solid rock < 0 into open flyable airspace > 0).
    """
    nx, ny, nz = dims
    dx = (bounds_max[0] - bounds_min[0]) / (nx - 1)
    dy = (bounds_max[1] - bounds_min[1]) / (ny - 1)
    dz = (bounds_max[2] - bounds_min[2]) / (nz - 1)
    bx0, by0, bz0 = bounds_min

    # Sample flat 1D SDF grid
    stride_y = nx
    stride_z = nx * ny
    grid = [0.0] * (nx * ny * nz)
    for k in range(nz):
        zz = bz0 + k * dz
        kz = k * stride_z
        for j in range(ny):
            yy = by0 + j * dy
            jy = kz + j * stride_y
            for i in range(nx):
                xx = bx0 + i * dx
                grid[jy + i] = sdf(xx, yy, zz)

    # Corner offsets of a unit voxel cell
    corners = (
        (0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0),
        (0, 0, 1), (1, 0, 1), (0, 1, 1), (1, 1, 1),
    )
    cube_edges = (
        (0, 1), (2, 3), (4, 5), (6, 7),
        (0, 2), (1, 3), (4, 6), (5, 7),
        (0, 4), (1, 5), (2, 6), (3, 7),
    )

    cell_to_v = [-1] * (nx * ny * nz)
    verts: List[Vec3] = []

    for k in range(nz - 1):
        kz = k * stride_z
        for j in range(ny - 1):
            jy = kz + j * stride_y
            for i in range(nx - 1):
                vals = (
                    grid[jy + i],
                    grid[jy + i + 1],
                    grid[jy + stride_y + i],
                    grid[jy + stride_y + i + 1],
                    grid[jy + stride_z + i],
                    grid[jy + stride_z + i + 1],
                    grid[jy + stride_z + stride_y + i],
                    grid[jy + stride_z + stride_y + i + 1],
                )
                neg = 0
                for val in vals:
                    if val < 0.0:
                        neg += 1
                if neg == 0 or neg == 8:
                    continue

                sx = sy = sz = 0.0
                cnt = 0
                for a, b in cube_edges:
                    va, vb = vals[a], vals[b]
                    if (va < 0.0) == (vb < 0.0):
                        continue
                    denom = vb - va
                    t = 0.5 if abs(denom) < 1e-9 else clamp01(-va / denom)
                    ca, cb = corners[a], corners[b]
                    sx += ca[0] + (cb[0] - ca[0]) * t
                    sy += ca[1] + (cb[1] - ca[1]) * t
                    sz += ca[2] + (cb[2] - ca[2]) * t
                    cnt += 1
                inv = 1.0 / max(1, cnt)
                vx = bx0 + (i + sx * inv) * dx
                vy = by0 + (j + sy * inv) * dy
                vz = bz0 + (k + sz * inv) * dz
                cell_to_v[jy + i] = len(verts)
                verts.append((vx, vy, vz))

    # Emit 1 quad (2 tris) for each sign-changing interior grid edge
    tris: List[Tuple[int, int, int]] = []

    def add_oriented_quad(a: int, b: int, c: int, d: int, g_hint: Vec3) -> None:
        if a < 0 or b < 0 or c < 0 or d < 0:
            return
        pa, pb, pc, pd = verts[a], verts[b], verts[c], verts[d]
        n1 = v_cross(v_sub(pb, pa), v_sub(pc, pa))
        if v_dot(n1, g_hint) >= 0.0:
            tris.append((a, b, c))
            tris.append((a, c, d))
        else:
            tris.append((a, c, b))
            tris.append((a, d, c))

    # X-aligned edges (i,j,k) -> (i+1,j,k): 4 cells around edge in (j,k) plane
    for k in range(1, nz - 1):
        for j in range(1, ny - 1):
            for i in range(nx - 1):
                v0 = grid[k * stride_z + j * stride_y + i]
                v1 = grid[k * stride_z + j * stride_y + i + 1]
                if (v0 < 0.0) == (v1 < 0.0):
                    continue
                c0 = cell_to_v[(k - 1) * stride_z + (j - 1) * stride_y + i]
                c1 = cell_to_v[(k - 1) * stride_z + j * stride_y + i]
                c2 = cell_to_v[k * stride_z + j * stride_y + i]
                c3 = cell_to_v[k * stride_z + (j - 1) * stride_y + i]
                # Edge points from negative (rock) to positive (air) along +X if v1 > v0
                g_hint = (1.0 if v1 > v0 else -1.0, 0.0, 0.0)
                add_oriented_quad(c0, c1, c2, c3, g_hint)

    # Y-aligned edges
    for k in range(1, nz - 1):
        for j in range(ny - 1):
            for i in range(1, nx - 1):
                v0 = grid[k * stride_z + j * stride_y + i]
                v1 = grid[k * stride_z + (j + 1) * stride_y + i]
                if (v0 < 0.0) == (v1 < 0.0):
                    continue
                c0 = cell_to_v[(k - 1) * stride_z + j * stride_y + (i - 1)]
                c1 = cell_to_v[k * stride_z + j * stride_y + (i - 1)]
                c2 = cell_to_v[k * stride_z + j * stride_y + i]
                c3 = cell_to_v[(k - 1) * stride_z + j * stride_y + i]
                g_hint = (0.0, 1.0 if v1 > v0 else -1.0, 0.0)
                add_oriented_quad(c0, c1, c2, c3, g_hint)

    # Z-aligned edges
    for k in range(nz - 1):
        for j in range(1, ny - 1):
            for i in range(1, nx - 1):
                v0 = grid[k * stride_z + j * stride_y + i]
                v1 = grid[(k + 1) * stride_z + j * stride_y + i]
                if (v0 < 0.0) == (v1 < 0.0):
                    continue
                c0 = cell_to_v[k * stride_z + (j - 1) * stride_y + (i - 1)]
                c1 = cell_to_v[k * stride_z + j * stride_y + (i - 1)]
                c2 = cell_to_v[k * stride_z + j * stride_y + i]
                c3 = cell_to_v[k * stride_z + (j - 1) * stride_y + i]
                g_hint = (0.0, 0.0, 1.0 if v1 > v0 else -1.0)
                add_oriented_quad(c0, c1, c2, c3, g_hint)

    # 1 gentle Laplacian smoothing pass
    if smooth_weight > 0.0 and verts:
        adj: List[List[int]] = [[] for _ in range(len(verts))]
        for a, b, c in tris:
            adj[a].extend((b, c))
            adj[b].extend((a, c))
            adj[c].extend((a, b))
        new_verts: List[Vec3] = []
        for idx, p in enumerate(verts):
            nb = adj[idx]
            if not nb:
                new_verts.append(p)
                continue
            inv = 1.0 / len(nb)
            ax = sum(verts[j][0] for j in nb) * inv
            ay = sum(verts[j][1] for j in nb) * inv
            az = sum(verts[j][2] for j in nb) * inv
            new_verts.append((
                p[0] + (ax - p[0]) * smooth_weight,
                p[1] + (ay - p[1]) * smooth_weight,
                p[2] + (az - p[2]) * smooth_weight,
            ))
        verts = new_verts

    return verts, tris


# ---------------------------------------------------------------------------
# Crystal clusters & portal beacon rings
# ---------------------------------------------------------------------------

def _basis_from_up(up: Vec3) -> Tuple[Vec3, Vec3, Vec3]:
    up = v_norm(up)
    ref = (0.0, 1.0, 0.0) if abs(up[1]) < 0.9 else (1.0, 0.0, 0.0)
    right = v_norm(v_cross(up, ref))
    fwd = v_norm(v_cross(right, up))
    return right, up, fwd


def add_crystal_spire(
    out_tris: List[Tuple[Vec3, Vec3, Vec3, Vec3, Vec2, Vec2, Vec2]],
    base: Vec3,
    direction: Vec3,
    radius: float,
    height: float,
) -> None:
    right, up, fwd = _basis_from_up(direction)
    sides = 5
    base_ring = []
    mid_ring = []
    for i in range(sides):
        a = 2.0 * math.pi * i / sides
        ca, sa = math.cos(a), math.sin(a)
        radial = v_add(v_scale(right, ca), v_scale(fwd, sa))
        base_ring.append(v_add(base, v_scale(radial, radius)))
        mid_ring.append(v_add(v_add(base, v_scale(up, height * 0.72)), v_scale(radial, radius * 0.78)))
    tip = v_add(base, v_scale(up, height))

    def emit(p0: Vec3, p1: Vec3, p2: Vec3, hint: Vec3) -> None:
        n = v_cross(v_sub(p1, p0), v_sub(p2, p0))
        ln = v_len(n)
        if ln < 1e-4:
            return
        n = v_scale(n, 1.0 / ln)
        if v_dot(n, hint) < 0.0:
            p1, p2 = p2, p1
            n = v_scale(n, -1.0)
        out_tris.append((p0, p1, p2, n, (0.0, 0.0), (1.0, 0.0), (0.5, 1.0)))

    center_mid = v_add(base, v_scale(up, height * 0.36))
    for i in range(sides):
        j = (i + 1) % sides
        fc = v_avg([base_ring[i], base_ring[j], mid_ring[j], mid_ring[i]])
        hint = v_sub(fc, center_mid)
        emit(base_ring[i], base_ring[j], mid_ring[j], hint)
        emit(base_ring[i], mid_ring[j], mid_ring[i], hint)
        tfc = v_avg([mid_ring[i], mid_ring[j], tip])
        thint = v_add(v_sub(tfc, center_mid), v_scale(up, radius * 0.5))
        emit(mid_ring[i], mid_ring[j], tip, thint)


def add_crystal_clusters_from_sdf(
    sdf: Callable[[float, float, float], float],
    candidates: List[Vec3],
    out_tris: List[Tuple[Vec3, Vec3, Vec3, Vec3, Vec2, Vec2, Vec2]],
    base_scale: float,
    seed: int,
) -> None:
    """Snap crystal clusters directly onto the SDF rock surface facing open cavern space."""
    rng = random.Random(seed)
    for cx, cy, cz in candidates:
        # Walk along gradient until near surface (|sdf| < 350)
        px, py, pz = cx, cy, cz
        for _ in range(8):
            d = sdf(px, py, pz)
            if abs(d) < 250.0:
                break
            g = sdf_gradient(sdf, px, py, pz)
            px -= g[0] * d * 0.7
            py -= g[1] * d * 0.7
            pz -= g[2] * d * 0.7
        n = sdf_gradient(sdf, px, py, pz)
        # Embed root slightly inside rock so zero gaps ever appear
        root = (px - n[0] * 350.0, py - n[1] * 350.0, pz - n[2] * 350.0)
        r_b, _, f_b = _basis_from_up(n)
        for k in range(3):
            tilt_r = rng.uniform(-0.42, 0.42)
            tilt_f = rng.uniform(-0.42, 0.42)
            dir_v = v_norm(v_add(n, v_add(v_scale(r_b, tilt_r), v_scale(f_b, tilt_f))))
            off = v_add(v_scale(r_b, rng.uniform(-0.4, 0.4) * base_scale), v_scale(f_b, rng.uniform(-0.4, 0.4) * base_scale))
            add_crystal_spire(
                out_tris,
                v_add(root, off),
                dir_v,
                radius=base_scale * rng.uniform(0.32, 0.56),
                height=base_scale * rng.uniform(1.35, 2.35),
            )


def add_portal_ring(
    out_tris: List[Tuple[Vec3, Vec3, Vec3, Vec3, Vec2, Vec2, Vec2]],
    center: Vec3,
    axis: Vec3,
    inner_r: float,
    outer_r: float,
    width: float,
    segments: int = 24,
) -> None:
    """Build a hollow glowing beacon torus band with circumferential scrolling UVs."""
    right, up, fwd = _basis_from_up(axis)
    hw = width * 0.5

    def ring_pt(ang: float, rad: float, axial: float) -> Vec3:
        radial = v_add(v_scale(right, math.cos(ang)), v_scale(fwd, math.sin(ang)))
        return v_add(v_add(center, v_scale(radial, rad)), v_scale(up, axial))

    def emit_q(p0: Vec3, p1: Vec3, p2: Vec3, p3: Vec3, u0: float, u1: float, hint: Vec3) -> None:
        n = v_cross(v_sub(p1, p0), v_sub(p2, p0))
        ln = v_len(n)
        if ln < 1e-4:
            return
        n = v_scale(n, 1.0 / ln)
        if v_dot(n, hint) < 0.0:
            p0, p1, p2, p3 = p0, p3, p2, p1
            n = v_scale(n, -1.0)
        out_tris.append((p0, p1, p2, n, (u0, 0.0), (u1, 0.0), (u1, 1.0)))
        out_tris.append((p0, p2, p3, n, (u0, 0.0), (u1, 1.0), (u0, 1.0)))

    for i in range(segments):
        a0 = 2.0 * math.pi * i / segments
        a1 = 2.0 * math.pi * (i + 1) / segments
        u0 = i / float(segments)
        u1 = (i + 1) / float(segments)
        mid_a = 0.5 * (a0 + a1)
        out_dir = v_add(v_scale(right, math.cos(mid_a)), v_scale(fwd, math.sin(mid_a)))
        in_dir = v_scale(out_dir, -1.0)

        # Outer band, inner band, front & back bevel faces
        o_b0, o_b1 = ring_pt(a0, outer_r, -hw), ring_pt(a1, outer_r, -hw)
        o_f0, o_f1 = ring_pt(a0, outer_r, hw), ring_pt(a1, outer_r, hw)
        i_b0, i_b1 = ring_pt(a0, inner_r, -hw), ring_pt(a1, inner_r, -hw)
        i_f0, i_f1 = ring_pt(a0, inner_r, hw), ring_pt(a1, inner_r, hw)

        emit_q(o_b0, o_b1, o_f1, o_f0, u0, u1, out_dir)
        emit_q(i_f0, i_f1, i_b1, i_b0, u0, u1, in_dir)
        emit_q(i_f0, o_f0, o_f1, i_f1, u0, u1, up)
        emit_q(o_b0, i_b0, i_b1, o_b1, u0, u1, v_scale(up, -1.0))


# ---------------------------------------------------------------------------
# Assemble each cavern model and export strict glTF 2.0 GLB
# ---------------------------------------------------------------------------

def _pad4(data: bytes, fill: bytes) -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + fill * (4 - rem)


def build_cavern_model(spec: dict) -> dict:
    t0 = time.time()
    sdf = spec["sdf"]
    bmin, bmax = spec["bounds"]
    dims = spec["dims"]
    target_extent = spec["target_extent"]

    verts, raw_tris = extract_surface_nets(sdf, bmin, bmax, dims, smooth_weight=0.28)
    half_ext = target_extent * 0.5

    # Build flat rock triangle list with per-face normals & box UVs
    rock_tris: List[Tuple[Vec3, Vec3, Vec3, Vec3, Vec2, Vec2, Vec2]] = []
    for a, b, c in raw_tris:
        p0, p1, p2 = verts[a], verts[b], verts[c]
        n = v_cross(v_sub(p1, p0), v_sub(p2, p0))
        ln = v_len(n)
        if ln < 1e-4:
            continue
        n = v_scale(n, 1.0 / ln)
        # Double-check winding agrees strictly with SDF gradient
        fc = v_avg([p0, p1, p2])
        g = sdf_gradient(sdf, fc[0], fc[1], fc[2])
        if v_dot(n, g) < 0.0:
            p1, p2 = p2, p1
            n = v_scale(n, -1.0)
        uv0 = _box_uv(p0, n, half_ext)
        uv1 = _box_uv(p1, n, half_ext)
        uv2 = _box_uv(p2, n, half_ext)
        rock_tris.append((p0, p1, p2, n, uv0, uv1, uv2))

    # Build crystal clusters snapped onto interior SDF walls
    cyan_tris: List[Tuple[Vec3, Vec3, Vec3, Vec3, Vec2, Vec2, Vec2]] = []
    amber_tris: List[Tuple[Vec3, Vec3, Vec3, Vec3, Vec2, Vec2, Vec2]] = []
    if spec["cyan_crystals"]:
        add_crystal_clusters_from_sdf(sdf, spec["cyan_crystals"], cyan_tris, spec["crystal_scale"], seed=spec["seed"])
    if spec["amber_crystals"]:
        add_crystal_clusters_from_sdf(sdf, spec["amber_crystals"], amber_tris, spec["crystal_scale"], seed=spec["seed"] + 55)

    # Build portal guide beacon rings (separate glTF mesh named portal_guide_glow so HullCollision skips them!)
    portal_tris: List[Tuple[Vec3, Vec3, Vec3, Vec3, Vec2, Vec2, Vec2]] = []
    for center, axis, ir, or_, width in spec["portals"]:
        add_portal_ring(portal_tris, center, axis, ir, or_, width, segments=24)

    # Scale uniformly so the combined GLB largest extent equals target_extent EXACTLY
    # (so ModCrates.InstantiateFitted maps GLB coordinates 1:1 with zero drift)
    mn = [1e18, 1e18, 1e18]
    mx = [-1e18, -1e18, -1e18]
    for grp in (rock_tris, cyan_tris, amber_tris, portal_tris):
        for p0, p1, p2, *_ in grp:
            for p in (p0, p1, p2):
                for k in range(3):
                    if p[k] < mn[k]:
                        mn[k] = p[k]
                    if p[k] > mx[k]:
                        mx[k] = p[k]
    cur_extent = max(mx[0] - mn[0], mx[1] - mn[1], mx[2] - mn[2])
    scale = target_extent / cur_extent

    def scale_grp(grp):
        return [
            (v_scale(p0, scale), v_scale(p1, scale), v_scale(p2, scale), n, uv0, uv1, uv2)
            for p0, p1, p2, n, uv0, uv1, uv2 in grp
        ]

    rock_tris = scale_grp(rock_tris)
    cyan_tris = scale_grp(cyan_tris)
    amber_tris = scale_grp(amber_tris)
    portal_tris = scale_grp(portal_tris)

    dt = time.time() - t0
    print(
        f"  Built {spec['name']}: rock={len(rock_tris)} tris, "
        f"cyan={len(cyan_tris)}, amber={len(amber_tris)}, portals={len(portal_tris)} "
        f"(scale={scale:.4f}, {dt:.2f}s)"
    )
    return {
        "name": spec["name"],
        "file": spec["file"],
        "target_extent": target_extent,
        "scale": scale,
        "sdf": sdf,
        "rock": rock_tris,
        "cyan": cyan_tris,
        "amber": amber_tris,
        "portal": portal_tris,
        "portals_raw": spec["portals"],
    }


def export_cavern_glb(model: dict, out_path: Path) -> None:
    bin_parts: List[bytes] = []
    buffer_views: List[dict] = []
    accessors: List[dict] = []
    offset = 0

    def append_bytes(raw: bytes, target: int) -> int:
        nonlocal offset
        padded = _pad4(raw, b"\x00")
        idx = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(raw), "target": target})
        bin_parts.append(padded)
        offset += len(padded)
        return idx

    def pack_primitive(tri_list, mat_idx: int) -> Optional[dict]:
        if not tri_list:
            return None
        pos_buf = bytearray()
        nrm_buf = bytearray()
        uv_buf = bytearray()
        idx_buf = bytearray()
        mn = [1e18, 1e18, 1e18]
        mx = [-1e18, -1e18, -1e18]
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
        bv_pos = append_bytes(bytes(pos_buf), 34962)
        bv_nrm = append_bytes(bytes(nrm_buf), 34962)
        bv_uv = append_bytes(bytes(uv_buf), 34962)
        bv_idx = append_bytes(bytes(idx_buf), 34963)
        acc_pos = len(accessors)
        accessors.append({
            "bufferView": bv_pos, "componentType": 5126, "count": vi, "type": "VEC3",
            "min": [round(x, 3) for x in mn], "max": [round(x, 3) for x in mx],
        })
        acc_nrm = len(accessors)
        accessors.append({"bufferView": bv_nrm, "componentType": 5126, "count": vi, "type": "VEC3"})
        acc_uv = len(accessors)
        accessors.append({"bufferView": bv_uv, "componentType": 5126, "count": vi, "type": "VEC2"})
        acc_idx = len(accessors)
        accessors.append({"bufferView": bv_idx, "componentType": 5125, "count": vi, "type": "SCALAR"})
        return {
            "attributes": {"POSITION": acc_pos, "NORMAL": acc_nrm, "TEXCOORD_0": acc_uv},
            "indices": acc_idx,
            "material": mat_idx,
            "mode": 4,
        }

    materials = [
        {"name": ROCK_MAT, "pbrMetallicRoughness": {"baseColorFactor": [0.46, 0.48, 0.52, 1.0], "metallicFactor": 0.12, "roughnessFactor": 0.88}},
        {"name": CRYSTAL_CYAN_MAT, "pbrMetallicRoughness": {"baseColorFactor": [0.16, 0.72, 0.94, 1.0], "metallicFactor": 0.25, "roughnessFactor": 0.12}, "emissiveFactor": [0.22, 0.88, 1.0]},
        {"name": CRYSTAL_AMBER_MAT, "pbrMetallicRoughness": {"baseColorFactor": [0.95, 0.60, 0.16, 1.0], "metallicFactor": 0.35, "roughnessFactor": 0.14}, "emissiveFactor": [1.0, 0.66, 0.16]},
        {"name": PORTAL_GLOW_MAT, "pbrMetallicRoughness": {"baseColorFactor": [0.28, 0.88, 1.0, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.20}, "emissiveFactor": [0.28, 0.88, 1.0]},
    ]

    meshes = []
    nodes = []
    children = []

    rock_prims = []
    rp = pack_primitive(model["rock"], 0)
    if rp:
        rock_prims.append(rp)
    meshes.append({"name": "cavern_rock", "primitives": rock_prims})
    nodes.append({"name": "cavern_rock", "mesh": len(meshes) - 1})
    children.append(len(nodes) - 1)

    crys_prims = []
    cp = pack_primitive(model["cyan"], 1)
    if cp:
        crys_prims.append(cp)
    ap = pack_primitive(model["amber"], 2)
    if ap:
        crys_prims.append(ap)
    if crys_prims:
        meshes.append({"name": "cavern_crystals", "primitives": crys_prims})
        nodes.append({"name": "cavern_crystals", "mesh": len(meshes) - 1})
        children.append(len(nodes) - 1)

    pp = pack_primitive(model["portal"], 3)
    if pp:
        # Mesh & node name MUST contain "glow" so HullCollision.IsHullMesh skips beacon rings!
        meshes.append({"name": "portal_guide_glow", "primitives": [pp]})
        nodes.append({"name": "portal_guide_glow", "mesh": len(meshes) - 1})
        children.append(len(nodes) - 1)

    root_idx = len(nodes)
    nodes.append({"name": model["name"], "children": children})

    bin_blob = _pad4(b"".join(bin_parts), b"\x00")
    gltf = {
        "asset": {"version": "2.0", "generator": "build_proving_ground.py"},
        "scene": 0,
        "scenes": [{"nodes": [root_idx]}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_blob)}],
    }
    json_blob = _pad4(json.dumps(gltf, separators=(",", ":")).encode("utf-8"), b" ")
    total = 12 + 8 + len(json_blob) + 8 + len(bin_blob)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(json_blob), 0x4E4F534A))
        f.write(json_blob)
        f.write(struct.pack("<II", len(bin_blob), 0x004E4942))
        f.write(bin_blob)


CAVERN_SPECS = [
    {
        "name": "cavern_titan",
        "file": "models/cavern_titan.glb",
        "sdf": sdf_titan,
        "bounds": ((-43000.0, -32000.0, -43000.0), (43000.0, 32000.0, 43000.0)),
        "dims": (36, 28, 36),
        "target_extent": 84000.0,
        "crystal_scale": 1900.0,
        "seed": 11,
        "cyan_crystals": [
            (0.0, -10000.0, 11000.0), (0.0, -10000.0, -11000.0),
            (11000.0, -10000.0, 0.0), (-11000.0, -10000.0, 0.0),
            (11400.0, 0.0, 11400.0), (-11400.0, 0.0, -11400.0),
            (5500.0, 9500.0, -5500.0), (-5500.0, 9500.0, 5500.0),
        ],
        "amber_crystals": [
            (15000.0, -8500.0, -12000.0), (-15000.0, -8500.0, 12000.0),
            (4800.0, -5000.0, 25000.0), (-4800.0, -5000.0, -25000.0),
            (25000.0, -5000.0, 4800.0), (-25000.0, -5000.0, -4800.0),
        ],
        "portals": [
            ((0.0, 0.0, 35500.0), (0.0, 0.0, 1.0), 8200.0, 9300.0, 1100.0),
            ((0.0, 0.0, -35500.0), (0.0, 0.0, -1.0), 8200.0, 9300.0, 1100.0),
            ((35500.0, 0.0, 0.0), (1.0, 0.0, 0.0), 8200.0, 9300.0, 1100.0),
            ((-35500.0, 0.0, 0.0), (-1.0, 0.0, 0.0), 8200.0, 9300.0, 1100.0),
            ((0.0, 24500.0, 0.0), (0.0, 1.0, 0.0), 7400.0, 8400.0, 1000.0),
        ],
        # Centerlines for SDF flyability validation (>= 4000 clearance radius!)
        "tunnels": [
            [(0.0, 0.0, z) for z in range(-40000, 40001, 2500)],
            [(x, 0.0, 0.0) for x in range(-40000, 40001, 2500)],
            [(0.0, y, 0.0) for y in range(-8000, 30001, 2500)],
        ],
    },
    {
        "name": "cavern_bore",
        "file": "models/cavern_bore.glb",
        "sdf": sdf_bore,
        "bounds": ((-24000.0, -22000.0, -33000.0), (24000.0, 22000.0, 33000.0)),
        "dims": (32, 28, 36),
        "target_extent": 62000.0,
        "crystal_scale": 1500.0,
        "seed": 29,
        "cyan_crystals": [
            (-7500.0, 5000.0, -6000.0), (7500.0, 5000.0, 6000.0),
        ],
        "amber_crystals": [
            (0.0, -7800.0, 5500.0), (0.0, -7800.0, -5500.0),
            (-9000.0, -3000.0, 0.0), (2000.0, -4500.0, 18000.0),
            (-2000.0, -4500.0, -18000.0), (14000.0, -3500.0, 3000.0),
        ],
        "portals": [
            ((0.0, 1500.0, 27200.0), (0.0, 0.0, 1.0), 7000.0, 8000.0, 950.0),
            ((0.0, -1500.0, -27200.0), (0.0, 0.0, -1.0), 7000.0, 8000.0, 950.0),
            ((19000.0, 500.0, 0.0), (1.0, 0.0, 0.0), 6600.0, 7600.0, 950.0),
        ],
        "tunnels": [
            [
                (math.sin((-1.0 + 2.0 * k / 20.0) * math.pi) * 3200.0,
                 math.sin((-1.0 + 2.0 * k / 20.0) * math.pi * 0.5) * 1600.0,
                 (-1.0 + 2.0 * k / 20.0) * 30000.0)
                for k in range(21)
            ],
            [(x, 0.0, 0.0) for x in range(0, 24001, 2000)],
        ],
    },
    {
        "name": "cavern_arch",
        "file": "models/cavern_arch.glb",
        "sdf": sdf_arch,
        "bounds": ((-26000.0, -21000.0, -25000.0), (26000.0, 21000.0, 25000.0)),
        "dims": (34, 28, 34),
        "target_extent": 50000.0,
        "crystal_scale": 1400.0,
        "seed": 47,
        "cyan_crystals": [
            (7500.0, -6800.0, 7500.0), (-7500.0, -6800.0, 7500.0),
            (7500.0, -6800.0, -7500.0), (-7500.0, -6800.0, -7500.0),
            (6500.0, 7500.0, -6500.0), (-6500.0, 7500.0, 6500.0),
        ],
        "amber_crystals": [
            (0.0, -7200.0, 12000.0), (0.0, -7200.0, -12000.0),
        ],
        "portals": [
            ((0.0, 0.0, 20500.0), (0.0, 0.0, 1.0), 7500.0, 8450.0, 900.0),
            ((0.0, 0.0, -20500.0), (0.0, 0.0, -1.0), 7500.0, 8450.0, 900.0),
            ((21500.0, 400.0, 0.0), (1.0, 0.0, 0.0), 7200.0, 8150.0, 900.0),
            ((-21500.0, 400.0, 0.0), (-1.0, 0.0, 0.0), 7200.0, 8150.0, 900.0),
        ],
        "tunnels": [
            [(0.0, 0.0, z) for z in range(-24000, 24001, 2000)],
            [(x, 400.0, 0.0) for x in range(-24000, 24001, 2000)],
        ],
    },
]


# ---------------------------------------------------------------------------
# Procedural PBR maps, seamless skybox nebula, sun, planet disc & map sphere
# ---------------------------------------------------------------------------

def _seamless_noise_2d(w: int, h: int, seed: int, octaves: int = 4) -> Image.Image:
    """Fast tileable grayscale cloud image generated low-res and bicubic-upscaled."""
    rng = random.Random(seed)
    acc = [0.0] * (w * h)
    amp = 1.0
    total_amp = 0.0
    gw, gh = 16, 8
    for _ in range(octaves):
        tile = Image.new("L", (gw, gh))
        tpx = tile.load()
        for y in range(gh):
            for x in range(gw):
                tpx[x, y] = rng.randint(0, 255)
        # Wrap padding horizontally so bicubic resize has zero seam at u=0/1!
        padded = Image.new("L", (gw + 4, gh))
        padded.paste(tile, (2, 0))
        padded.paste(tile.crop((gw - 2, 0, gw, gh)), (0, 0))
        padded.paste(tile.crop((0, 0, 2, gh)), (gw + 2, 0))
        up = padded.resize((int(w * (gw + 4) / gw), h), Image.Resampling.BICUBIC)
        crop_x = int(w * 2 / gw)
        layer = up.crop((crop_x, 0, crop_x + w, h))
        lpx = layer.get_flattened_data()
        for i, val in enumerate(lpx):
            acc[i] += val * amp
        total_amp += amp
        amp *= 0.52
        gw = min(w, gw * 2)
        gh = min(h, gh * 2)
    out = Image.new("L", (w, h))
    out.putdata([clamp_byte(v / total_amp) for v in acc])
    return out


def generate_textures(mod_dir: Path) -> None:
    tex_dir = mod_dir / "textures"
    sky_dir = mod_dir / "sky"
    tex_dir.mkdir(parents=True, exist_ok=True)
    sky_dir.mkdir(parents=True, exist_ok=True)

    # 1. Rock diffuse, normal, and URP metallicSmoothness (512x512)
    n_base = _seamless_noise_2d(512, 512, seed=701, octaves=5)
    n_fine = _seamless_noise_2d(512, 512, seed=702, octaves=4)
    bp = n_base.load()
    fp = n_fine.load()

    diff = Image.new("RGB", (512, 512))
    dpx = diff.load()
    height_grid = [[0.0] * 512 for _ in range(512)]
    ms = Image.new("RGBA", (512, 512))
    mpx = ms.load()

    # Add crater rings & silicate ore cracks
    rng = random.Random(709)
    craters = [(rng.randint(0, 511), rng.randint(0, 511), rng.uniform(14.0, 42.0)) for _ in range(28)]

    for y in range(512):
        for x in range(512):
            v = bp[x, y] / 255.0 * 0.72 + fp[x, y] / 255.0 * 0.28
            h_val = v
            dpx[x, y] = _blend((52, 55, 64), (132, 134, 142), v)
            # Subtle cool basalt / warm ochre mineral variation
            if v > 0.68:
                dpx[x, y] = _blend(dpx[x, y], (164, 148, 126), (v - 0.68) * 1.4)
            elif v < 0.28:
                dpx[x, y] = _blend(dpx[x, y], (28, 32, 42), (0.28 - v) * 2.0)
            height_grid[y][x] = h_val
            metal = 0.08 + (0.28 if v > 0.72 else 0.0)
            smooth = 0.16 + 0.18 * v
            mpx[x, y] = (clamp_byte(metal * 255), 0, 0, clamp_byte(smooth * 255))

    # Stamp tile-wrapped craters onto height & diffuse
    for cx, cy, cr in craters:
        r_i = int(cr) + 4
        for dy in range(-r_i, r_i + 1):
            yy = (cy + dy) % 512
            for dx in range(-r_i, r_i + 1):
                xx = (cx + dx) % 512
                dist = math.sqrt(dx * dx + dy * dy) / cr
                if dist < 1.0:
                    bowl = (dist * dist - 1.0) * 0.35
                    rim = math.exp(-((dist - 0.88) / 0.14) ** 2) * 0.25
                    height_grid[yy][xx] = max(0.0, min(1.0, height_grid[yy][xx] + bowl + rim))
                    r, g, b_ = dpx[xx, yy]
                    if dist < 0.78:
                        dpx[xx, yy] = _blend((r, g, b_), (30, 32, 38), (0.78 - dist) * 0.5)
                    elif rim > 0.08:
                        dpx[xx, yy] = _blend((r, g, b_), (160, 162, 168), rim * 0.8)

    diff.save(tex_dir / "rock_diffuse.png", "PNG")
    ms.save(tex_dir / "rock_metallic.png", "PNG")

    nrm = Image.new("RGB", (512, 512))
    npx = nrm.load()
    for y in range(512):
        ym = (y - 1) % 512
        yp = (y + 1) % 512
        for x in range(512):
            xm = (x - 1) % 512
            xp = (x + 1) % 512
            dx = (height_grid[y][xp] - height_grid[y][xm]) * 4.5
            dy = (height_grid[yp][x] - height_grid[ym][x]) * 4.5
            nx_, ny_, nz_ = -dx, dy, 1.0
            ln = math.sqrt(nx_ * nx_ + ny_ * ny_ + nz_ * nz_)
            npx[x, y] = (
                clamp_byte((nx_ / ln * 0.5 + 0.5) * 255.0),
                clamp_byte((ny_ / ln * 0.5 + 0.5) * 255.0),
                clamp_byte((nz_ / ln * 0.5 + 0.5) * 255.0),
            )
    nrm.save(tex_dir / "rock_normal.png", "PNG")

    # 2. Portal beacon dashed holographic ring texture (512x512, white/cyan on black for GoF2/ModGlow)
    pr = Image.new("RGB", (512, 512), (0, 0, 0))
    prd = ImageDraw.Draw(pr)
    for x in range(0, 512, 64):
        prd.rectangle((x + 8, 96, x + 52, 416), fill=(255, 255, 255))
        prd.polygon([(x + 30, 64), (x + 56, 256), (x + 30, 448), (x + 16, 256)], fill=(255, 255, 255))
    # Bright continuous top/bottom rails
    prd.rectangle((0, 42, 512, 74), fill=(220, 220, 220))
    prd.rectangle((0, 438, 512, 470), fill=(220, 220, 220))
    pr = pr.filter(ImageFilter.GaussianBlur(radius=3.5))
    pr.save(tex_dir / "portal_ring.png", "PNG")

    # 3. Seamless 2048x1024 equirectangular nebula panorama
    nb1 = _seamless_noise_2d(512, 256, seed=801, octaves=5)
    nb2 = _seamless_noise_2d(512, 256, seed=802, octaves=4)
    p1 = nb1.load()
    p2 = nb2.load()
    neb_small = Image.new("RGB", (512, 256))
    np_ = neb_small.load()
    for y in range(256):
        lat = (y / 255.0 - 0.5) * 2.0  # -1..1
        band = math.exp(-(lat * lat) * 5.2)
        for x in range(512):
            v1 = p1[x, y] / 255.0
            v2 = p2[x, y] / 255.0
            teal = max(0.0, v1 - 0.34) * 1.45 * (0.45 + 0.55 * band)
            amber = max(0.0, v2 - 0.52) * 1.75 * band
            indigo = max(0.0, 0.72 - v1) * 0.35
            rr = clamp_byte(4 + indigo * 38 + teal * 28 + amber * 225)
            gg = clamp_byte(7 + indigo * 26 + teal * 145 + amber * 120)
            bb = clamp_byte(14 + indigo * 96 + teal * 190 + amber * 48)
            np_[x, y] = (rr, gg, bb)
    nebula = neb_small.resize((2048, 1024), Image.Resampling.BICUBIC)
    # Add crisp star clusters directly at full res
    sd = ImageDraw.Draw(nebula)
    srng = random.Random(811)
    for _ in range(1800):
        sx = srng.randint(0, 2047)
        sy = srng.randint(0, 1023)
        br = srng.randint(155, 255)
        tint = srng.choice([(br, br, br), (int(br * 0.78), int(br * 0.90), br), (br, int(br * 0.88), int(br * 0.70))])
        if srng.random() < 0.08:
            sd.ellipse((sx - 1, sy - 1, sx + 1, sy + 1), fill=tint)
        else:
            sd.point((sx, sy), fill=tint)
    nebula.save(sky_dir / "proving_nebula.png", "PNG")

    # 4. Sun texture (512x512, fading smoothly to pure black well inside edges!)
    sun = Image.new("RGB", (512, 512), (0, 0, 0))
    spx = sun.load()
    for y in range(512):
        dy = (y - 255.5) / 255.5
        for x in range(512):
            dx = (x - 255.5) / 255.5
            r = math.sqrt(dx * dx + dy * dy)
            if r >= 0.82:
                continue
            core = math.exp(-(r * r) / (0.14 * 0.14))
            halo = math.exp(-(r * r) / (0.34 * 0.34)) * 0.72
            edge_fade = clamp01((0.82 - r) / 0.25)
            val = (core + halo) * edge_fade
            spx[x, y] = (
                clamp_byte(min(1.0, val * 1.15) * 255),
                clamp_byte(min(1.0, val * 0.94 + core * 0.12) * 255),
                clamp_byte(min(1.0, val * 0.62 + core * 0.40) * 255),
            )
    sun.save(tex_dir / "proving_sun.png", "PNG")

    # 5. Orbit planet disc RGBA (512x512 transparent outside sphere)
    pn = _seamless_noise_2d(512, 512, seed=901, octaves=5)
    pnp = pn.load()
    planet = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    plpx = planet.load()
    ldir = v_norm((0.55, 0.32, 0.76))
    for y in range(512):
        ny_ = -(y - 255.5) / 218.0
        for x in range(512):
            nx_ = (x - 255.5) / 218.0
            r2 = nx_ * nx_ + ny_ * ny_
            if r2 > 1.0:
                continue
            nz_ = math.sqrt(1.0 - r2)
            alpha = 255 if r2 < 0.96 else clamp_byte((1.0 - r2) / 0.04 * 255)
            nv = pnp[x, y] / 255.0
            band = 0.5 + 0.5 * math.sin(ny_ * 11.0 + nv * 2.2)
            alb = _blend((58, 72, 92), (146, 134, 118), nv * 0.7 + band * 0.3)
            ndotl = max(0.06, nx_ * ldir[0] + ny_ * ldir[1] + nz_ * ldir[2])
            rim = math.pow(1.0 - nz_, 2.8) * 0.45
            plpx[x, y] = (
                clamp_byte(alb[0] * ndotl + rim * 90),
                clamp_byte(alb[1] * ndotl + rim * 180),
                clamp_byte(alb[2] * ndotl + rim * 235),
                alpha,
            )
    planet.save(tex_dir / "hollow_planet.png", "PNG")

    # 6. Star map sphere texture (1024x512 2:1 equirectangular)
    mp_n = _seamless_noise_2d(512, 256, seed=911, octaves=5)
    mp_p = mp_n.load()
    m_small = Image.new("RGB", (512, 256))
    msx = m_small.load()
    for y in range(256):
        lat = (y / 255.0 - 0.5) * 2.0
        for x in range(512):
            nv = mp_p[x, y] / 255.0
            band = 0.5 + 0.5 * math.sin(lat * 8.0 + nv * 2.4)
            col = _blend((48, 66, 86), (162, 142, 116), nv * 0.65 + band * 0.35)
            if abs(lat) > 0.78:
                col = _blend(col, (186, 206, 224), (abs(lat) - 0.78) * 3.0)
            msx[x, y] = col
    m_small.resize((1024, 512), Image.Resampling.BICUBIC).save(tex_dir / "hollow_map.png", "PNG")


# ---------------------------------------------------------------------------
# Pure-Python software 3D renderer (exterior, cutaway, and cockpit POV!)
# ---------------------------------------------------------------------------

def _look_at_basis(eye: Vec3, target: Vec3, up_hint: Vec3 = (0.0, 1.0, 0.0)) -> Tuple[Vec3, Vec3, Vec3]:
    fwd = v_norm(v_sub(target, eye))
    right = v_norm(v_cross(fwd, up_hint))
    up = v_norm(v_cross(right, fwd))
    return right, up, fwd


def render_cavern(
    model: dict,
    width: int,
    height: int,
    eye: Vec3,
    target: Vec3,
    ortho_scale: Optional[float] = None,
    fov_deg: float = 42.0,
    cutaway_y: Optional[float] = None,
    markers: Optional[List[Tuple[Vec3, Tuple[int, int, int], str]]] = None,
    bg_top: Tuple[int, int, int] = (7, 13, 24),
    bg_bot: Tuple[int, int, int] = (14, 28, 46),
    fog_dist: float = 135000.0,
) -> Image.Image:
    img = Image.new("RGB", (width, height), bg_top)
    px = img.load()
    for y in range(height):
        c = _blend(bg_top, bg_bot, y / max(1, height - 1))
        for x in range(width):
            px[x, y] = c

    right, up, fwd = _look_at_basis(eye, target)
    key_dir = v_norm((0.45, 0.72, -0.52))
    fill_dir = v_norm((-0.55, -0.25, 0.78))
    aspect = width / float(height)
    tan_half = math.tan(math.radians(fov_deg) * 0.5)

    zbuf = [1e18] * (width * height)
    em_layer = Image.new("RGB", (width, height), (0, 0, 0))
    empx = em_layer.load()

    def project(p: Vec3) -> Optional[Tuple[float, float, float]]:
        rel = v_sub(p, eye)
        x = v_dot(rel, right)
        y = v_dot(rel, up)
        z = v_dot(rel, fwd)
        if ortho_scale is not None:
            return (
                (x / (ortho_scale * aspect) * 0.5 + 0.5) * width,
                (-y / ortho_scale * 0.5 + 0.5) * height,
                z,
            )
        if z <= 80.0:
            return None
        return (
            (x / (z * tan_half * aspect) * 0.5 + 0.5) * width,
            (-y / (z * tan_half) * 0.5 + 0.5) * height,
            z,
        )

    groups = [
        (model["rock"], (0.50, 0.52, 0.56), False),
        (model["cyan"], (0.24, 0.90, 1.00), True),
        (model["amber"], (1.00, 0.68, 0.20), True),
        (model["portal"], (0.30, 0.92, 1.00), True),
    ]

    fog_c = (0.06, 0.12, 0.20)
    for tri_list, base_col, is_emit in groups:
        for p0, p1, p2, n, *_ in tri_list:
            if cutaway_y is not None and max(p0[1], p1[1], p2[1]) > cutaway_y:
                continue
            fc = v_avg([p0, p1, p2])
            view_dir = fwd if ortho_scale is not None else v_norm(v_sub(fc, eye))
            ndotv = v_dot(n, view_dir)
            if cutaway_y is None and not is_emit and ndotv >= 0.0:
                continue
            # On cutaways render backfaces darker so thick hollow rock shells read crisply
            eff_n = n if ndotv < 0.0 else v_scale(n, -1.0)
            is_cut_back = (cutaway_y is not None and not is_emit and ndotv >= 0.0)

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
            max_x = min(width - 1, int(math.ceil(max(x0, x1, x2))))
            min_y = max(0, int(math.floor(min(y0, y1, y2))))
            max_y = min(height - 1, int(math.ceil(max(y0, y1, y2))))
            if min_x > max_x or min_y > max_y:
                continue

            if is_emit:
                col_rgb = (clamp_byte(base_col[0] * 255), clamp_byte(base_col[1] * 255), clamp_byte(base_col[2] * 255))
            else:
                lit = 0.24 + 0.72 * max(0.0, v_dot(eff_n, key_dir)) + 0.30 * max(0.0, v_dot(eff_n, fill_dir))
                if is_cut_back:
                    # Rock crust interior cross-section tinted subtle slate-brown
                    alb = (0.28, 0.25, 0.24)
                    lit *= 0.72
                else:
                    # Subtle depth/elevation shading helps caverns read dramatically
                    elev = clamp01((fc[1] + 20000.0) / 40000.0)
                    alb = (base_col[0] * (0.82 + 0.28 * elev), base_col[1] * (0.82 + 0.26 * elev), base_col[2] * (0.86 + 0.22 * elev))
                fog_t = clamp01((0.33 * (z0 + z1 + z2)) / fog_dist) * (0.12 if cutaway_y is not None else 0.55)
                col_rgb = (
                    clamp_byte((alb[0] * lit * (1.0 - fog_t) + fog_c[0] * fog_t) * 255),
                    clamp_byte((alb[1] * lit * (1.0 - fog_t) + fog_c[1] * fog_t) * 255),
                    clamp_byte((alb[2] * lit * (1.0 - fog_t) + fog_c[2] * fog_t) * 255),
                )

            inv_d = 1.0 / denom
            for sy in range(min_y, max_y + 1):
                py_f = sy + 0.5
                row_off = sy * width
                for sx in range(min_x, max_x + 1):
                    px_f = sx + 0.5
                    w0 = ((y1 - y2) * (px_f - x2) + (x2 - x1) * (py_f - y2)) * inv_d
                    w1 = ((y2 - y0) * (px_f - x2) + (x0 - x2) * (py_f - y2)) * inv_d
                    w2 = 1.0 - w0 - w1
                    if w0 < -1e-4 or w1 < -1e-4 or w2 < -1e-4:
                        continue
                    z = w0 * z0 + w1 * z1 + w2 * z2
                    idx = row_off + sx
                    if z < zbuf[idx]:
                        zbuf[idx] = z
                        px[sx, sy] = col_rgb
                        if is_emit:
                            empx[sx, sy] = col_rgb

    bloom = em_layer.filter(ImageFilter.GaussianBlur(radius=3.5))
    bpx = bloom.load()
    for y in range(height):
        for x in range(width):
            br, bg, bb = bpx[x, y]
            if br or bg or bb:
                cr, cg, cb = px[x, y]
                px[x, y] = (min(255, cr + int(br * 0.95)), min(255, cg + int(bg * 0.95)), min(255, cb + int(bb * 0.95)))

    if markers:
        draw = ImageDraw.Draw(img)
        font = ImageFont.load_default()
        for mp, mcol, label in markers:
            qp = project(mp)
            if qp is None:
                continue
            mx, my = int(round(qp[0])), int(round(qp[1]))
            r = 5
            draw.ellipse((mx - r, my - r, mx + r, my + r), outline=mcol, width=2)
            draw.text((mx + 8, my - 6), label, fill=mcol, font=font)

    return img


def generate_branding_and_sheet(models: List[dict], mod_dir: Path, sheet_path: Optional[Path]) -> None:
    titan, bore, arch = models
    font = ImageFont.load_default()

    # 1. Mods screen preview.png (640 x 360)
    prev = Image.new("RGB", (640, 360), (6, 12, 22))
    hero = render_cavern(titan, 408, 240, eye=(68000.0, 36000.0, -78000.0), target=(0.0, 0.0, 0.0), fov_deg=38.0)
    prev.paste(hero, (0, 0))
    pov = render_cavern(titan, 230, 240, eye=(0.0, 2600.0, -76000.0), target=(0.0, -800.0, 0.0), fov_deg=50.0, fog_dist=130000.0)
    prev.paste(pov, (410, 0))

    cut_t = render_cavern(titan, 212, 118, eye=(0.0, 95000.0, -200.0), target=(0.0, 0.0, 0.0), ortho_scale=46000.0, cutaway_y=1500.0)
    ext_b = render_cavern(bore, 212, 118, eye=(48000.0, 28000.0, -58000.0), target=(0.0, 0.0, 0.0), fov_deg=40.0)
    ext_a = render_cavern(arch, 212, 118, eye=(44000.0, 24000.0, -48000.0), target=(0.0, 0.0, 0.0), fov_deg=40.0)
    prev.paste(cut_t, (0, 242))
    prev.paste(ext_b, (214, 242))
    prev.paste(ext_a, (428, 242))

    pd = ImageDraw.Draw(prev)
    pd.text((12, 10), "EVERSPACE PROVING GROUND", fill=(235, 245, 255), font=font)
    pd.text((12, 24), "Testing System + Ship-Accessible Hollow Caverns", fill=(115, 206, 245), font=font)
    pd.text((418, 10), "Titan Portal POV", fill=(185, 235, 255), font=font)
    pd.text((8, 248), "Titan Cutaway", fill=(220, 238, 255), font=font)
    pd.text((222, 248), "Borehole Monolith", fill=(255, 214, 155), font=font)
    pd.text((436, 248), "Shattered Arch", fill=(165, 232, 255), font=font)
    prev.save(mod_dir / "preview.png", "PNG")

    # 2. Campaign card cards/proving_ground.png (290 x 448 portrait)
    (mod_dir / "cards").mkdir(parents=True, exist_ok=True)
    card = render_cavern(
        titan, 290, 448,
        eye=(0.0, 5000.0, -86000.0), target=(0.0, -500.0, 0.0),
        fov_deg=52.0, bg_top=(6, 12, 26), bg_bot=(16, 40, 62), fog_dist=135000.0,
    )
    cd = ImageDraw.Draw(card)
    cd.rectangle((0, 0, 289, 447), outline=(88, 188, 238), width=2)
    cd.text((18, 18), "EVERSPACE", fill=(118, 214, 255), font=font)
    cd.text((18, 34), "TESTING SYSTEM", fill=(226, 240, 255), font=font)
    card.save(mod_dir / "cards" / "proving_ground.png", "PNG")

    # 3. Verification contact sheet (strictly outside git!)
    if sheet_path is None:
        return
    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    sheet = Image.new("RGB", (1320, 960), (8, 12, 20))
    sd = ImageDraw.Draw(sheet)

    # Row 1: Exterior 3/4 views of all 3 hollow asteroids
    ex_views = [
        (titan, "Titan Hollow (4.2 km) - Exterior", (72000.0, 34000.0, -82000.0), (0.0, 0.0, 0.0)),
        (bore, "Borehole Monolith (3.1 km) - Exterior", (52000.0, 28000.0, -62000.0), (0.0, 0.0, 0.0)),
        (arch, "Shattered Arch (2.5 km) - Exterior", (46000.0, 25000.0, -52000.0), (0.0, 0.0, 0.0)),
    ]
    for i, (m, label, eye, tgt) in enumerate(ex_views):
        im = render_cavern(m, 424, 290, eye=eye, target=tgt, fov_deg=40.0)
        x = 12 + i * 436
        sheet.paste(im, (x, 12))
        sd.rectangle((x, 12, x + 423, 301), outline=(66, 98, 134), width=1)
        sd.text((x + 10, 20), label, fill=(235, 245, 255), font=font)

    # Row 2: Equatorial horizontal cutaway cross-sections (y <= 1500) + loot/trigger markers!
    titan_markers = [
        ((0.0, -1500.0, 0.0), (255, 220, 60), "VAULT"),
        ((10500.0, 3500.0, 0.0), (255, 86, 86), "T1"),
        ((-10500.0, 3500.0, 0.0), (255, 86, 86), "T2"),
        ((0.0, 7500.0, -9000.0), (255, 86, 86), "T3"),
    ]
    bore_markers = [((0.0, 0.0, 0.0), (140, 230, 255), "CLOAKED")]
    arch_markers = [((0.0, 0.0, 0.0), (140, 230, 255), "CLOAKED")]
    cut_views = [
        (titan, "Titan Cutaway (y<=1500) + Vault & Triggers", 46000.0, titan_markers),
        (bore, "Borehole Cutaway (y<=1500) + S-Tunnel", 35000.0, bore_markers),
        (arch, "Shattered Arch Cutaway (y<=1500)", 29000.0, arch_markers),
    ]
    for i, (m, label, osz, mks) in enumerate(cut_views):
        im = render_cavern(m, 424, 300, eye=(0.0, 100000.0, -100.0), target=(0.0, 0.0, 0.0), ortho_scale=osz, cutaway_y=1500.0, markers=mks)
        x = 12 + i * 436
        sheet.paste(im, (x, 316))
        sd.rectangle((x, 316, x + 423, 615), outline=(66, 98, 134), width=1)
        sd.text((x + 10, 324), label, fill=(235, 245, 255), font=font)

    # Row 3: First-person cockpit POV straight into Titan Hollow entrance & Borehole portal
    pov1 = render_cavern(titan, 648, 316, eye=(0.0, 2400.0, -64000.0), target=(0.0, -600.0, 0.0), fov_deg=54.0, fog_dist=115000.0,
                         markers=[((0.0, -1500.0, 0.0), (255, 220, 60), "VAULT")])
    pov2 = render_cavern(bore, 636, 316, eye=(0.0, 1200.0, -48000.0), target=(0.0, 0.0, 0.0), fov_deg=52.0, fog_dist=92000.0,
                         markers=[((0.0, 0.0, 0.0), (140, 230, 255), "CLOAKED")])
    sheet.paste(pov1, (12, 630))
    sheet.paste(pov2, (672, 630))
    sd.rectangle((12, 630, 659, 945), outline=(66, 98, 134), width=1)
    sd.rectangle((672, 630, 1307, 945), outline=(66, 98, 134), width=1)
    sd.text((22, 638), "Cockpit POV: Entering The Titan Hollow (-Z Portal -> Central Vault)", fill=(235, 245, 255), font=font)
    sd.text((682, 638), "Cockpit POV: Entering Borehole Monolith (S-Tunnel)", fill=(235, 245, 255), font=font)

    sheet.save(sheet_path, "PNG")
    print(f"Wrote verification sheet: {sheet_path}")


# ---------------------------------------------------------------------------
# Strict GLB, SDF clearance, JSON schema & PNG validation
# ---------------------------------------------------------------------------

def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(f"VALIDATION FAILED: {msg}")


def validate_glb(path: Path, expected_extent: float) -> None:
    raw = path.read_bytes()
    _assert(len(raw) >= 28, f"{path.name}: too small")
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    _assert(magic == 0x46546C67 and version == 2 and total_len == len(raw), f"{path.name}: bad GLB header")
    jlen, jtype = struct.unpack_from("<II", raw, 12)
    _assert(jtype == 0x4E4F534A and jlen % 4 == 0, f"{path.name}: bad JSON chunk")
    jend = 20 + jlen
    gltf = json.loads(raw[20:jend].decode("utf-8"))
    blen, btype = struct.unpack_from("<II", raw, jend)
    _assert(btype == 0x004E4942 and blen % 4 == 0 and jend + 8 + blen == len(raw), f"{path.name}: bad BIN chunk")
    bin_data = raw[jend + 8 : jend + 8 + blen]

    _assert(gltf.get("scene") == 0 and len(gltf.get("scenes", [])) == 1, f"{path.name}: missing default scene")
    _assert("images" not in gltf, f"{path.name}: should not embed images")
    _assert(len(gltf.get("buffers", [])) == 1 and "uri" not in gltf["buffers"][0], f"{path.name}: expected 1 embedded buffer")

    mat_names = [m["name"] for m in gltf["materials"]]
    _assert(mat_names == ALL_MATERIALS, f"{path.name}: materials {mat_names} != {ALL_MATERIALS}")
    for a in mat_names:
        for b_ in mat_names:
            if a != b_:
                _assert(a.lower() not in b_.lower(), f"material substring collision: {a!r} in {b_!r}")

    mesh_names = [m["name"] for m in gltf["meshes"]]
    _assert("portal_guide_glow" in mesh_names, f"{path.name}: missing separate portal_guide_glow mesh")
    _assert("cavern_rock" in mesh_names, f"{path.name}: missing cavern_rock mesh")
    # Ensure HullCollision.IsHullMesh won't accidentally skip rock/crystals!
    for mn_ in ("cavern_rock", "cavern_crystals"):
        if mn_ in mesh_names:
            low = mn_.lower()
            for forbidden in ("_add", "_lights", "glow", "_lod_1"):
                _assert(forbidden not in low, f"{path.name}: hull mesh {mn_} contains {forbidden!r}")

    bvs = gltf["bufferViews"]
    accs = gltf["accessors"]
    gmin = [1e18, 1e18, 1e18]
    gmax = [-1e18, -1e18, -1e18]
    total_tris = 0

    for mesh in gltf["meshes"]:
        for prim in mesh["primitives"]:
            attrs = prim["attributes"]
            ap, an, au, ai = accs[attrs["POSITION"]], accs[attrs["NORMAL"]], accs[attrs["TEXCOORD_0"]], accs[prim["indices"]]
            _assert("min" in ap and "max" in ap, f"{path.name}: missing min/max")
            cnt = ap["count"]
            _assert(cnt % 3 == 0 and an["count"] == cnt and au["count"] == cnt and ai["count"] == cnt, f"{path.name}: count mismatch")
            total_tris += cnt // 3
            bp, bn, bu, bi = bvs[ap["bufferView"]], bvs[an["bufferView"]], bvs[au["bufferView"]], bvs[ai["bufferView"]]
            for bv in (bp, bn, bu, bi):
                _assert(bv["byteOffset"] % 4 == 0, f"{path.name}: unaligned bufferView")

            p_vals = [struct.unpack_from("<3f", bin_data, bp["byteOffset"] + i * 12) for i in range(cnt)]
            n_vals = [struct.unpack_from("<3f", bin_data, bn["byteOffset"] + i * 12) for i in range(cnt)]
            for p in p_vals:
                for k in range(3):
                    _assert(math.isfinite(p[k]), f"{path.name}: non-finite vertex")
                    gmin[k] = min(gmin[k], p[k])
                    gmax[k] = max(gmax[k], p[k])
            for n in n_vals:
                ln = v_len(n)
                _assert(math.isfinite(ln) and abs(ln - 1.0) < 1e-3, f"{path.name}: non-unit normal {ln}")
            for t in range(0, cnt, 3):
                p0, p1, p2 = p_vals[t], p_vals[t + 1], p_vals[t + 2]
                fn = v_cross(v_sub(p1, p0), v_sub(p2, p0))
                _assert(v_len(fn) > 1e-4, f"{path.name}: degenerate triangle")
                _assert(v_dot(v_norm(fn), n_vals[t]) > 0.99, f"{path.name}: winding/normal mismatch")

    ext = max(gmax[0] - gmin[0], gmax[1] - gmin[1], gmax[2] - gmin[2])
    _assert(abs(ext - expected_extent) < 1.0, f"{path.name}: extent {ext:.2f} != {expected_extent:.2f}")
    print(f"  GLB OK: {path.name} ({len(raw):,} B, {total_tris} tris, extent={ext:.1f})")


def validate_sdf_and_json(mod_dir: Path, built_models: Dict[str, dict]) -> None:
    # Check tunnel clearances directly against SDF (>= 4000 units = 200 m radius = 400 m diameter!)
    for spec in CAVERN_SPECS:
        sdf = spec["sdf"]
        sc = built_models[spec["file"]]["scale"]
        min_clr = 1e18
        for path_pts in spec["tunnels"]:
            for pt in path_pts:
                clr = sdf(pt[0], pt[1], pt[2]) * sc
                min_clr = min(min_clr, clr)
        _assert(min_clr >= 4000.0, f"{spec['name']}: tunnel clearance {min_clr:.1f} < 4000.0 units!")
        print(f"  SDF Tunnels OK: {spec['name']} min clearance radius = {min_clr:.1f} units ({min_clr * 0.1:.0f} m diameter)")

    # Validate mod.json
    mod_j = json.loads((mod_dir / "mod.json").read_text(encoding="utf-8"))
    for k in mod_j:
        _assert(k in MOD_FIELDS, f"mod.json unknown field {k}")
    _assert((mod_dir / mod_j["preview"]).is_file(), "mod.json preview missing")
    with Image.open(mod_dir / mod_j["preview"]) as im:
        _assert(im.size == (640, 360), f"preview.png size {im.size} != (640, 360)")

    # Validate systems.json
    systems = json.loads((mod_dir / "systems.json").read_text(encoding="utf-8"))
    for sy in systems:
        for k in sy:
            _assert(k in SYSTEM_FIELDS, f"systems.json unknown field {k}")
        _assert((mod_dir / sy["sunTexture"]).is_file(), "sunTexture missing")
        neb = mod_dir / sy["skybox"]["nebula"]
        with Image.open(neb) as im:
            _assert(im.size == (2048, 1024), f"nebula size {im.size} != (2048, 1024)")

    # Validate campaign.json
    camp = json.loads((mod_dir / "campaign.json").read_text(encoding="utf-8"))
    for k in camp:
        _assert(k in CAMPAIGN_FIELDS, f"campaign.json unknown field {k}")
    with Image.open(mod_dir / camp["image"]) as im:
        _assert(im.size == (290, 448), f"campaign card size {im.size} != (290, 448)")

    # Validate stations.json + exact game->GLB coordinate clearance of every container & trigger inside caverns!
    stations = json.loads((mod_dir / "stations.json").read_text(encoding="utf-8"))
    valid_cols = {"mesh", "hollow", "box", "none"}
    for st in stations:
        for k in st:
            _assert(k in STATION_FIELDS, f"stations.json unknown field {k}")
        for tex_key in ("planetTexture", "mapTexture"):
            if tex_key in st:
                _assert((mod_dir / st[tex_key]).is_file(), f"{st['id']}: missing {st[tex_key]}")
        orb = st.get("orbit")
        if not orb:
            continue
        for k in orb:
            _assert(k in ORBIT_FIELDS, f"{st['id']}: unknown orbit field {k}")
        props = orb.get("props", [])
        for p in props:
            for k in p:
                _assert(k in PROP_FIELDS, f"{st['id']}: unknown prop field {k}")
            _assert((mod_dir / p["model"]).is_file(), f"{st['id']}: missing prop model {p['model']}")
            _assert(p.get("collision", "mesh") in valid_cols, f"{st['id']}: invalid prop collision {p.get('collision')}")
        for pm in orb.get("propMaterials", []):
            for tf in ("diffuse", "normal", "metallicSmoothness", "emission"):
                if tf in pm:
                    _assert((mod_dir / pm[tf]).is_file(), f"{st['id']}: missing texture {pm[tf]}")

        # In The Hollow Belt, assert every cloaked/secure container & shot trigger sits >= 2500 units clear inside its prop!
        if st["id"] == "hollow_belt":
            ct = orb["containers"]
            zero_rot_props = [p for p in props if p.get("rotation", [0, 0, 0]) == [0, 0, 0]]
            pts_to_check: List[Tuple[str, Vec3]] = []
            for idx, pos in enumerate(ct.get("cloaked", [])):
                pts_to_check.append((f"cloaked[{idx}]", tuple(pos)))
            for idx, sec in enumerate(ct.get("secure", [])):
                pts_to_check.append((f"secure[{idx}].at", tuple(sec["at"])))
                for tidx, tp in enumerate(sec.get("triggers", [])):
                    pts_to_check.append((f"secure[{idx}].trigger[{tidx}]", tuple(tp)))

            for label, gpos in pts_to_check:
                gx, gy, gz = gpos
                # Find enclosing zero-rotation cavern prop
                found = False
                for p in zero_rot_props:
                    px, py, pz = p["at"]
                    # Game point G -> GLB local frame (glTF X-flip + OrbitLayout.ToUnity Z-flip)
                    lx, ly, lz = (px - gx, gy - py, pz - gz)
                    half = p["size"] * 0.5
                    if abs(lx) <= half and abs(ly) <= half and abs(lz) <= half:
                        bm = built_models[p["model"]]
                        sc = bm["scale"]
                        clr = bm["sdf"](lx / sc, ly / sc, lz / sc) * sc
                        _assert(clr >= 2500.0, f"{label} at game {gpos} inside {p['model']}: SDF clearance {clr:.1f} < 2500.0!")
                        print(f"  Loot/Trigger OK: {label} inside {p['model']} clearance = {clr:.1f} units ({clr * 0.05:.1f} m)")
                        found = True
                        break
                _assert(found, f"{label} at game {gpos} is not inside any zero-rotation cavern prop!")

    print(f"JSON & Asset OK: {len(systems)} system, {len(stations)} stations, 0 unknown fields")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and validate the Everspace Proving Ground testing system.")
    parser.add_argument("--validate", action="store_true", help="Run strict GLB, SDF clearance, JSON, and PNG checks.")
    parser.add_argument("--no-sheet", action="store_true", help="Skip external verification contact sheet.")
    parser.add_argument("--sheet", type=Path, default=DEFAULT_SHEET, help="Verification sheet PNG output path.")
    args = parser.parse_args()

    print("Generating hollow cavern asteroid GLBs via SDF + Surface Nets...")
    models_list: List[dict] = []
    built_map: Dict[str, dict] = {}
    for spec in CAVERN_SPECS:
        m = build_cavern_model(spec)
        export_cavern_glb(m, MOD_DIR / spec["file"])
        models_list.append(m)
        built_map[spec["file"]] = m

    print("Generating procedural rock PBR maps, portal ring, skybox nebula, sun, and planet art...")
    generate_textures(MOD_DIR)

    print("Rendering preview.png, campaign card, and verification cutaway sheet...")
    generate_branding_and_sheet(models_list, MOD_DIR, None if args.no_sheet else args.sheet)

    if args.validate:
        print("Running strict validation suite...")
        for spec in CAVERN_SPECS:
            validate_glb(MOD_DIR / spec["file"], spec["target_extent"])
        validate_sdf_and_json(MOD_DIR, built_map)

    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
