#!/usr/bin/env python3
"""
OMNI-CONSOLE FORGE — Unified Repository Builder & Asset Manifest Generator
==========================================================================
Scans `Console art assets/` inside the `ConsoleForge` repo root, merges:
  - Existing Skyrealm assets (`01`–`07`, `sbx_*`, `art/tiles`, `art/fx`, `art/details`, `art/windows`)
  - Normalized Stitch assets (`08_Panel_Faces`–`22_Hidden_Alarms`, `slices/`)
  - Any raw un-normalized Stitch sheets or external CC0 PNG packs
into a clean, web-ready `assets/` tree with a single unified `assets/asset_manifest.json`,
auto-paired interactive states (`_open`/`_closed`, `_lit`/`_unlit`, etc.), and a `.gitignore`.

Usage (from your `ConsoleForge` repo root):
  pip install pillow numpy
  python build_consoleforge_repo.py
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image


# ---------------------------------------------------------------------------
# 1. FOLDER & KEYWORD ROUTING RULES
# ---------------------------------------------------------------------------
BATCH_DIR_PATTERN = re.compile(r"^(\d{2}_[A-Za-z0-9_-]+)$")

KEYWORD_ROUTING: List[Tuple[List[str], str, str]] = [
    # Existing Skyrealm sbx_* prefixes (01 - 07)
    (["sbx_sw_"],        "01_Switches_Toggles",       "rgba"),
    (["sbx_toggle"],     "01_Switches_Toggles",       "rgba"),
    (["sbx_rocker"],     "01_Switches_Toggles",       "rgba"),
    (["sbx_paddle"],     "01_Switches_Toggles",       "rgba"),
    (["sbx_lever"],      "01_Switches_Toggles",       "rgba"),
    (["sbx_cov_"],       "02_Switch_Covers_Guards",   "rgba"),
    (["sbx_guard"],      "02_Switch_Covers_Guards",   "rgba"),
    (["sbx_btn_"],       "03_Buttons_Emergency",      "rgba"),
    (["sbx_estop"],      "03_Buttons_Emergency",      "rgba"),
    (["sbx_knob_"],      "04_Knobs_Dials_Keylocks",   "rgba"),
    (["sbx_dial"],       "04_Knobs_Dials_Keylocks",   "rgba"),
    (["sbx_key"],        "04_Knobs_Dials_Keylocks",   "rgba"),
    (["sbx_crys"],       "05_Crystals_Fuses_Readouts","rgba"),
    (["sbx_fuse"],       "05_Crystals_Fuses_Readouts","rgba"),
    (["sbx_readout"],    "05_Crystals_Fuses_Readouts","rgba"),
    (["sbx_meter"],      "06_Gauges_Meters",          "rgba"),
    (["sbx_gauge"],      "06_Gauges_Meters",          "rgba"),
    (["sbx_lamp"],       "07_Indicators_Lamps",       "rgba"),
    (["sbx_led"],        "07_Indicators_Lamps",       "rgba"),

    # Round 2 Gap-Fill Explicit IDs
    (["g_1"],            "19_Ports_Biometrics",       "auto"),
    (["biopricker"],     "19_Ports_Biometrics",       "auto"),
    (["g_2"],            "11_Lamps",                  "auto"),
    (["gems", "bezel"],  "11_Lamps",                  "auto"),
    (["g_3"],            "17_Expanded_Inputs",        "auto"),
    (["multistyle"],     "17_Expanded_Inputs",        "auto"),
    (["g_4a"],           "22_Hidden_Alarms",          "black_overlay"),
    (["uv_ink"],         "22_Hidden_Alarms",          "black_overlay"),
    (["uv", "security"], "22_Hidden_Alarms",          "black_overlay"),
    (["g_4b"],           "20_Power_Cores",            "auto"),
    (["backup_battery"], "20_Power_Cores",            "auto"),

    # Batch 1 Tiles
    (["tex_"],           "08_Panel_Faces",            "tile"),
    (["pcb"],            "08_Panel_Faces",            "tile"),
    (["diamond_tread"],  "08_Panel_Faces",            "tile"),
    (["enamel_"],        "08_Panel_Faces",            "tile"),

    # Batches 2 - 15
    (["frame"],          "09_Frames_Trim",            "auto"),
    (["bezel"],          "10_Bezels_Screens",         "auto"),
    (["nixie"],          "10_Bezels_Screens",         "auto"),
    (["lamp"],           "11_Lamps",                  "auto"),
    (["indicator"],      "11_Lamps",                  "auto"),
    (["meter"],          "12_Meters",                 "auto"),
    (["pipe"],           "13_Pipes_Cables",           "auto"),
    (["gear"],           "13_Pipes_Cables",           "auto"),
    (["plate"],          "14_Plates_Hardware",        "auto"),
    (["fastener"],       "14_Plates_Hardware",        "auto"),
    (["overlay"],        "15_Overlays",               "black_overlay"),
    (["grime"],          "15_Overlays",               "black_overlay"),
    (["flap_"],          "16_Split_Flap",             "auto"),
    (["split_flap"],     "16_Split_Flap",             "auto"),
    (["chiclet"],        "17_Expanded_Inputs",        "auto"),
    (["keypad"],         "17_Expanded_Inputs",        "auto"),
    (["guard"],          "17_Expanded_Inputs",        "auto"),
    (["slider"],         "17_Expanded_Inputs",        "auto"),
    (["joystick"],       "17_Expanded_Inputs",        "auto"),
    (["crystal"],        "18_Power_Crystals_Fuses",   "auto"),
    (["fuse"],           "18_Power_Crystals_Fuses",   "auto"),
    (["scomp"],          "19_Ports_Biometrics",       "auto"),
    (["retinal"],        "19_Ports_Biometrics",       "auto"),
    (["media_drive"],    "19_Ports_Biometrics",       "auto"),
    (["oauth"],          "19_Ports_Biometrics",       "auto"),
    (["power_core"],     "20_Power_Cores",            "auto"),
    (["maglock"],        "20_Power_Cores",            "auto"),
    (["subdeck"],        "21_Security_PCB_Wires",     "auto"),
    (["wire"],           "21_Security_PCB_Wires",     "auto"),
    (["bypass"],         "21_Security_PCB_Wires",     "auto"),
    (["alarm"],          "22_Hidden_Alarms",          "auto"),
]

STATE_SUFFIX_PAIRS: List[Tuple[str, str, str]] = [
    ("_open",   "_closed", "cover"),
    ("_lit",    "_unlit",  "lamp"),
    ("_on",     "_off",    "switch"),
    ("_up",     "_down",   "toggle"),
    ("_active", "_idle",   "indicator"),
    ("_intact", "_blown",  "fuse"),
    ("_intact", "_cut",    "wire"),
    ("_locked", "_unlocked","lock"),
]


# ---------------------------------------------------------------------------
# 2. IMAGE PROCESSING HELPERS
# ---------------------------------------------------------------------------
def has_magenta_bg(img: Image.Image) -> bool:
    """Detect if an image uses #FF00FF chroma-key background."""
    rgba = np.array(img.convert("RGBA"), dtype=np.int16)
    r, g, b, a = rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 2], rgba[:, :, 3]
    dist = np.sqrt((r - 255) ** 2 + g ** 2 + (b - 255) ** 2)
    magenta_pixels = np.sum((dist < 45) & (a > 200))
    return (magenta_pixels / max(1, r.size)) > 0.04


def chroma_key_magenta(img: Image.Image, tolerance: int = 65) -> Tuple[Image.Image, np.ndarray]:
    rgba = np.array(img.convert("RGBA"), dtype=np.int16)
    r, g, b, a = rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 2], rgba[:, :, 3]
    dist = np.sqrt((r - 255) ** 2 + g ** 2 + (b - 255) ** 2)
    is_bg = (dist <= tolerance) | (a < 16)
    edge_band = (~is_bg) & (dist <= tolerance + 35) & (r > g + 30) & (b > g + 30)

    out = rgba.astype(np.uint8)
    out[is_bg, 3] = 0

    if np.any(edge_band):
        factor = np.clip((dist[edge_band] - tolerance) / 35.0, 0.0, 1.0)
        out[edge_band, 3] = (out[edge_band, 3] * factor).astype(np.uint8)
        avg_rb = (r[edge_band] + b[edge_band]) // 2
        spill = np.clip(avg_rb - g[edge_band], 0, 255)
        out[edge_band, 0] = np.clip(r[edge_band] - int(0.65 * spill), 0, 255).astype(np.uint8)
        out[edge_band, 2] = np.clip(b[edge_band] - int(0.65 * spill), 0, 255).astype(np.uint8)

    fg_mask = out[:, :, 3] > 24
    return Image.fromarray(out, mode="RGBA"), fg_mask


def convert_black_overlay_to_alpha(img: Image.Image) -> Image.Image:
    gray = np.array(img.convert("L"), dtype=np.uint8)
    rgba = np.zeros((gray.shape[0], gray.shape[1], 4), dtype=np.uint8)
    rgba[:, :, 0] = 255
    rgba[:, :, 1] = 255
    rgba[:, :, 2] = 255
    rgba[:, :, 3] = gray
    return Image.fromarray(rgba, mode="RGBA")


def find_bounding_boxes(mask: np.ndarray, min_w: int = 16, min_h: int = 6, merge_pad: int = 4) -> List[Dict[str, int]]:
    h, w = mask.shape
    scale = 2 if max(h, w) > 1600 else 1
    work = mask[::scale, ::scale] if scale == 2 else mask
    wh, ww = work.shape
    visited = np.zeros((wh, ww), dtype=bool)
    raw_boxes: List[List[int]] = []

    ys, xs = np.nonzero(work)
    for idx in range(len(ys)):
        sy, sx = int(ys[idx]), int(xs[idx])
        if visited[sy, sx]:
            continue
        q = deque([(sy, sx)])
        visited[sy, sx] = True
        min_x = max_x = sx
        min_y = max_y = sy
        while q:
            cy, cx = q.popleft()
            if cx < min_x: min_x = cx
            if cx > max_x: max_x = cx
            if cy < min_y: min_y = cy
            if cy > max_y: max_y = cy
            if cy > 0 and work[cy - 1, cx] and not visited[cy - 1, cx]:
                visited[cy - 1, cx] = True; q.append((cy - 1, cx))
            if cy + 1 < wh and work[cy + 1, cx] and not visited[cy + 1, cx]:
                visited[cy + 1, cx] = True; q.append((cy + 1, cx))
            if cx > 0 and work[cy, cx - 1] and not visited[cy, cx - 1]:
                visited[cy, cx - 1] = True; q.append((cy, cx - 1))
            if cx + 1 < ww and work[cy, cx + 1] and not visited[cy, cx + 1]:
                visited[cy, cx + 1] = True; q.append((cy, cx + 1))

        x0 = max(0, min_x * scale - scale)
        y0 = max(0, min_y * scale - scale)
        x1 = min(w - 1, max_x * scale + scale)
        y1 = min(h - 1, max_y * scale + scale)
        if (x1 - x0 + 1) >= min_w and (y1 - y0 + 1) >= min_h:
            raw_boxes.append([x0, y0, x1, y1])

    merged = True
    while merged:
        merged = False
        next_boxes: List[List[int]] = []
        used = [False] * len(raw_boxes)
        for i in range(len(raw_boxes)):
            if used[i]:
                continue
            ax0, ay0, ax1, ay1 = raw_boxes[i]
            used[i] = True

            for j in range(i + 1, len(raw_boxes)):

                if used[j]:
                    continue
                bx0, by0, bx1, by1 = raw_boxes[j]
                if not (ax1 + merge_pad < bx0 or bx1 + merge_pad < ax0 or ay1 + merge_pad < by0 or by1 + merge_pad < ay0):

                    ax0, ay0 = min(ax0, bx0), min(ay0, by0)

                    ax1, ay1 = max(ax1, bx1), max(ay1, by1)

                    used[j] = True

                    merged = True

        next_boxes.append([ax0, ay0, ax1, ay1])

    raw_boxes = next_boxes

    tight: List[Dict[str, int]] = []

    for x0, y0, x1, y1 in raw_boxes:

        sub = mask[y0 : y1 + 1, x0 : x1 + 1]

        sy, sx = np.nonzero(sub)

        if len(sy) == 0:

            continue

        tx0, ty0 = int(x0 + sx.min()), int(y0 + sy.min())

        tx1, ty1 = int(x0 + sx.max()), int(y0 + sy.max())

        bw, bh = tx1 - tx0 + 1, ty1 - ty0 + 1

        if bw >= min_w and bh >= min_h:

            tight.append({"x": tx0, "y": ty0, "w": bw, "h": bh})

    if not tight:

        return []

    median_h = float(np.median([b["h"] for b in tight]))

    row_thresh = max(24.0, median_h * 0.45)

    tight.sort(key=lambda b: b["y"])

    rows: List[List[Dict[str, int]]] = []

    for b in tight:

        placed = False

        for row in rows:

            if abs(b["y"] - row[0]["y"]) <= row_thresh:

                row.append(b); placed = True; break

        if not placed:

            rows.append([b])

    ordered: List[Dict[str, int]] = []

    for row in rows:

        row.sort(key=lambda b: b["x"])

        ordered.extend(row)

    return ordered
---------------------------------------------------------------------------
3. ROUTE DISCOVERY & MANIFEST LOADING
---------------------------------------------------------------------------
def classify_path(rel_path: Path) -> Tuple[str, str, str]:
"""
Determine (target_rel_folder, target_filename, mode) inside assets/.
Modes: 'slice', 'art', 'tile', 'black_overlay', 'sheet_or_sprite'
"""
parts = list(rel_path.parts)
lower_parts = [p.lower() for p in parts]
fname = rel_path.name
# 1. Preserve pre-sliced individual sprites under slices/<sheet>/<sprite>.png
if "slices" in lower_parts:
idx = lower_parts.index("slices")
sub_parts = parts[idx:] # ['slices', '<sheet_id>', '.png']
target_dir = "/".join(sub_parts[:-1]) if len(sub_parts) > 1 else "slices"
return target_dir, fname, "slice"
# 2. Preserve existing art/<subcat>/... hierarchy (tiles, fx, details, windows)
if "art" in lower_parts:
idx = lower_parts.index("art")
sub_parts = parts[idx:]
target_dir = "/".join(sub_parts[:-1]) if len(sub_parts) > 1 else "art"
mode = "tile" if "tiles" in lower_parts else "art"
return target_dir, fname, mode
# 3. Check if already inside a numbered batch folder (01_... through 22_...)
for p in parts[:-1]:
if BATCH_DIR_PATTERN.match(p):
low = fname.lower()
if p.startswith("08_") or low.startswith("tex_"):
return p, fname, "tile"
if p.startswith("15_") or "overlay" in low or "uv_" in low:
if low.endswith("_alpha.png"):
return p, fname, "skip_alpha_dup"
return p, fname, "black_overlay"
return p, fname, "sheet_or_sprite"
# 4. Keyword routing for loose files / raw Stitch subfolders
haystack = str(rel_path).lower().replace("-", "").replace(" ", "")
slug = rel_path.parent.name if fname.lower() == "screen.png" else rel_path.stem
clean_fname = f"{re.sub(r'[^a-zA-Z0-9_.-]+', '_', slug)}.png" if fname.lower() == "screen.png" else fname
for keywords, folder, mode in KEYWORD_ROUTING:
if all(k in haystack for k in keywords):
return folder, clean_fname, mode
return "99_Unsorted", clean_fname, "sheet_or_sprite"
def load_manifests_recursive(source_dir: Path) -> Dict[str, Dict[str, Any]]:
"""Find and merge all JSON manifests (asset_audit_resolved.json, asset_audit.json, round_2...json)."""
merged: Dict[str, Dict[str, Any]] = {}
json_files = sorted(source_dir.rglob("*.json"))
# Load raw manifests first, then resolved manifests so resolved metadata wins
json_files.sort(key=lambda p: ("resolved" in p.name.lower(), p.name))
for jpath in json_files:
try:
data = json.loads(jpath.read_text(encoding="utf-8"))
except Exception:
continue
if not isinstance(data, dict):
continue
for section_key in ("atlases", "sheets", "overlays"):
section = data.get(section_key)
if isinstance(section, dict):
for key, entry in section.items():
if isinstance(entry, dict) and isinstance(entry.get("sprites"), dict):
merged[key] = entry
return merged
def match_manifest_sprites(stem: str, manifests: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
norm = stem.lower().replace("-", "")
for key, entry in manifests.items():
nkey = key.lower().replace("-", "")
if norm == nkey or norm in nkey or nkey in norm:
sprites = entry.get("sprites", {})
if sprites and all(isinstance(v, dict) and all(k in v for k in ("x", "y", "w", "h")) for v in sprites.values()):
return sprites
return None
def detect_state_pairs(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
"""Auto-pair interactive control states (_open/_closed, _lit/_unlit, etc.)."""
by_stem: Dict[str, Dict[str, Any]] = {it["id"]: it for it in items}
pairs: List[Dict[str, Any]] = []
seen_bases = set()
for item_id, item in by_stem.items():
for s_a, s_b, control_type in STATE_SUFFIX_PAIRS:
if item_id.endswith(s_a):
base = item_id[: -len(s_a)]
partner_id = base + s_b
if partner_id in by_stem and (base, control_type) not in seen_bases:
seen_bases.add((base, control_type))
pairs.append({
"base_id": base,
"control_type": control_type,
"category": item.get("category", ""),
"state_a": {"state": s_a.lstrip(""), "id": item_id, "path": item["path"]},
"state_b": {"state": s_b.lstrip(""), "id": partner_id, "path": by_stem[partner_id]["path"]},
})
return pairs
---------------------------------------------------------------------------
4. MAIN BUILDER PIPELINE
---------------------------------------------------------------------------
def build_repo(source_dir: Path, assets_dir: Path, tolerance: int, update_gitignore: bool) -> None:
if not source_dir.exists():
raise FileNotFoundError(f"Source directory not found: {source_dir}")
if assets_dir.exists():
shutil.rmtree(assets_dir)
assets_dir.mkdir(parents=True, exist_ok=True)
manifests = load_manifests_recursive(source_dir)
print(f"[INFO] Loaded {len(manifests)} sheet definitions from existing JSON manifests.")
# Collect all image files, skipping qa_overlays
image_files: List[Path] = []
for root, dirs, files in os.walk(source_dir):
dirs[:] = [d for d in dirs if d.lower() not in ("qa_overlays", "pycache", ".git")]
root_p = Path(root)
for fname in sorted(files):
if fname.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
image_files.append(root_p / fname)
catalog_tiles: List[Dict[str, Any]] = []
catalog_overlays: List[Dict[str, Any]] = []
catalog_sprites: List[Dict[str, Any]] = []
catalog_sheets: List[Dict[str, Any]] = []
catalog_art: List[Dict[str, Any]] = []
used_paths: Dict[str, int] = {}
def unique_dest(folder: str, fname: str) -> Tuple[Path, str]:
rel = f"{folder}/{fname}"
if rel in used_paths:
used_paths[rel] += 1
stem, ext = os.path.splitext(fname)
fname = f"{stem}_{used_paths[rel]}{ext}"
rel = f"{folder}/{fname}"
else:
used_paths[rel] = 1
dest = assets_dir / folder / fname
dest.parent.mkdir(parents=True, exist_ok=True)
return dest, f"assets/{rel}"
for img_path in image_files:
rel_path = img_path.relative_to(source_dir)
target_folder, target_fname, mode = classify_path(rel_path)
if mode == "skip_alpha_dup":
continue
img = Image.open(img_path)
stem = Path(target_fname).stem
# --- CASE A: Seamless Tiles (08_Panel_Faces & art/tiles) ---
if mode == "tile":
dest_path, web_path = unique_dest(target_folder, target_fname)
img.convert("RGB").save(dest_path)
catalog_tiles.append({
"id": stem,
"category": target_folder,
"path": web_path,
"width": img.width,
"height": img.height,
"tileable": True,
})
# --- CASE B: Black-Background Screen & UV Overlays (15_Overlays & G-4A) ---
elif mode == "black_overlay":
dest_path, web_path = unique_dest(target_folder, target_fname)
img.convert("RGB").save(dest_path)
alpha_img = convert_black_overlay_to_alpha(img)
alpha_dest, alpha_web_path = unique_dest(target_folder, f"{stem}_alpha.png")
alpha_img.save(alpha_dest)
explicit = match_manifest_sprites(stem, manifests)
sliced_children: List[Dict[str, Any]] = []
if explicit:
for sp_name, rect in explicit.items():
x, y, w, h = rect["x"], rect["y"], rect["w"], rect["h"]
crop = alpha_img.crop((x, y, min(alpha_img.width, x + w), min(alpha_img.height, y + h)))
sp_dest, sp_web = unique_dest(f"slices/{stem}", f"{sp_name}.png")
crop.save(sp_dest)
sp_entry = {
"id": sp_name,
"parent_sheet": stem,
"category": target_folder,
"path": sp_web,
"width": crop.width,
"height": crop.height,
"is_uv_decal": True,
}
sliced_children.append(sp_entry)
catalog_sprites.append(sp_entry)
catalog_overlays.append({
"id": stem,
"category": target_folder,
"path_screen": web_path,
"path_alpha": alpha_web_path,
"width": img.width,
"height": img.height,
"slice_count": len(sliced_children),
})
# --- CASE C: Pre-sliced individual PNGs (slices/<sheet>/<sprite>.png) ---
elif mode == "slice":
dest_path, web_path = unique_dest(target_folder, target_fname)
if has_magenta_bg(img):
keyed, _ = chroma_key_magenta(img, tolerance=tolerance)
keyed.save(dest_path)
else:
img.convert("RGBA").save(dest_path)
parent_sheet = Path(target_folder).name
catalog_sprites.append({
"id": stem,
"parent_sheet": parent_sheet,
"category": target_folder,
"path": web_path,
"width": img.width,
"height": img.height,
})
# --- CASE D: Existing art/ assets (art/fx, art/details, art/windows) ---
elif mode == "art":
dest_path, web_path = unique_dest(target_folder, target_fname)
if has_magenta_bg(img):
keyed, _ = chroma_key_magenta(img, tolerance=tolerance)
keyed.save(dest_path)
else:
img.convert("RGBA").save(dest_path)
entry = {
"id": stem,
"category": target_folder,
"path": web_path,
"width": img.width,
"height": img.height,
}
catalog_art.append(entry)
catalog_sprites.append(entry)
# --- CASE E: Numbered Batch Folders (Individual sbx_* sprites OR Multi-sprite Sheets) ---
else:
dest_path, web_path = unique_dest(target_folder, target_fname)
if has_magenta_bg(img):
keyed, fg_mask = chroma_key_magenta(img, tolerance=tolerance)
else:
keyed = img.convert("RGBA")
fg_mask = np.array(keyed)[:, :, 3] > 24
keyed.save(dest_path)
explicit = match_manifest_sprites(stem, manifests)
is_multi_sheet = bool(explicit) or max(img.width, img.height) >= 768
if is_multi_sheet:
if explicit:
boxes = explicit
else:
detected = find_bounding_boxes(fg_mask)
boxes = {f"{stem}_{i:02d}": b for i, b in enumerate(detected, start=1)}
# Only auto-slice if pre-sliced files weren't already imported for this sheet
already_sliced = any(s.get("parent_sheet") == stem for s in catalog_sprites)
if not already_sliced:
for sp_name, rect in boxes.items():
x, y, w, h = rect["x"], rect["y"], rect["w"], rect["h"]
crop = keyed.crop((x, y, min(keyed.width, x + w), min(keyed.height, y + h)))
sp_dest, sp_web = unique_dest(f"slices/{stem}", f"{sp_name}.png")
crop.save(sp_dest)
sp_meta = {
"id": sp_name,
"parent_sheet": stem,
"category": target_folder,
"path": sp_web,
"width": crop.width,
"height": crop.height,
}
for extra_key in ("pivot", "aperture", "state", "material"):
if extra_key in rect:
sp_meta[extra_key] = rect[extra_key]
catalog_sprites.append(sp_meta)
catalog_sheets.append({
"id": stem,
"category": target_folder,
"path": web_path,
"width": keyed.width,
"height": keyed.height,
"sprite_count": len(boxes),
})
else:
# Single standalone sprite (e.g., sbx_sw_toggle_up.png)
catalog_sprites.append({
"id": stem,
"category": target_folder,
"path": web_path,
"width": keyed.width,
"height": keyed.height,
})
# Deduplicate sprites by path (in case both slices/ and raw sheets were present)
dedup_sprites: Dict[str, Dict[str, Any]] = {}
for sp in catalog_sprites:
dedup_sprites[sp["path"]] = sp
final_sprites = sorted(dedup_sprites.values(), key=lambda x: (x["category"], x["id"]))
paired_controls = detect_state_pairs(final_sprites)
manifest = {
"project": "OMNI-CONSOLE FORGE",
"repo": "MindofCrayak/ConsoleForge",
"version": "3.0.0-unified",
"scale_yardstick": "6mm screw = 24x24px at 2x scale (HUD 0.5x = 12x12px)",
"counts": {
"tiles": len(catalog_tiles),
"overlays": len(catalog_overlays),
"sheets": len(catalog_sheets),
"sprites": len(final_sprites),
"paired_controls": len(paired_controls),
"art_extras": len(catalog_art),
},
"tiles": sorted(catalog_tiles, key=lambda x: (x["category"], x["id"])),
"overlays": sorted(catalog_overlays, key=lambda x: x["id"]),
"sheets": sorted(catalog_sheets, key=lambda x: (x["category"], x["id"])),
"paired_controls": paired_controls,
"sprites": final_sprites,
}
manifest_path = assets_dir / "asset_manifest.json"
manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
if update_gitignore:
gi_path = assets_dir.parent / ".gitignore"
existing = gi_path.read_text(encoding="utf-8") if gi_path.exists() else ""
rules = ["Console art assets/", "**/qa_overlays/", "pycache/", "*.pyc"]
additions = [r for r in rules if r not in existing]
if additions:
with gi_path.open("a", encoding="utf-8") as fh:
if existing and not existing.endswith("\n"):
fh.write("\n")
fh.write("\n# Raw unprocessed Stitch & local staging assets\n")
for r in additions:
fh.write(f"{r}\n")
print("\n" + "=" * 72)
print("CONSOLEFORGE REPO BUILD COMPLETE!")
print(f" Output Directory : {assets_dir}")
print(f" Master Manifest : {manifest_path}")
print(f" Seamless Tiles : {len(catalog_tiles)}")
print(f" Screen/UV Overlays: {len(catalog_overlays)}")
print(f" Master Sheets : {len(catalog_sheets)}")
print(f" Individual Sprites: {len(final_sprites)}")
print(f" Auto-Paired Controls: {len(paired_controls)}")
print("=" * 72)
def main() -> None:
parser = argparse.ArgumentParser(description="Build unified ConsoleForge assets/ tree & manifest.")
parser.add_argument("--source", default="Console art assets", help="Source folder (default: 'Console art assets')")
parser.add_argument("--output", default="assets", help="Target output folder (default: 'assets')")
parser.add_argument("--tolerance", type=int, default=65, help="Magenta #FF00FF key tolerance (default: 65)")
parser.add_argument("--no-gitignore", dest="gitignore", action="store_false", help="Do not update .gitignore")
args = parser.parse_args()
build_repo(Path(args.source), Path(args.output), args.tolerance, args.gitignore)
if name == "main":
main()

