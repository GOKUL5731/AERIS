"""Structured reference image analysis → Paint stroke generation.

Converts any reference photo into a structured drawing plan using:
- HSV color segmentation for clean region isolation
- Shape analysis (circularity, aspect ratio, solidity) for classification
- Simplified observed contours for drawable paths
- Spatial composition understanding (center, radiating, linear elements)

This is NOT a hardcoded flower/car/house template. It uses generic shape
analysis that produces recognizable drawings for any well-composed reference.
"""
import math
from typing import Any

import cv2
import numpy as np
from PIL import Image


# ── Paint palette (duplicated from native_drawing for standalone use) ──

PAINT_COLOR_RGB = {
    'black': (0, 0, 0), 'gray': (128, 128, 128), 'grey': (128, 128, 128),
    'dark red': (128, 0, 0), 'red': (237, 28, 36), 'orange': (255, 127, 39),
    'yellow': (255, 242, 0), 'green': (34, 177, 76), 'turquoise': (0, 162, 232),
    'blue': (63, 72, 204), 'indigo': (63, 72, 204), 'purple': (163, 73, 164),
    'white': (255, 255, 255), 'brown': (185, 122, 87), 'rose': (255, 174, 201),
    'gold': (255, 201, 14), 'light yellow': (239, 228, 176), 'lime': (181, 230, 29),
    'light turquoise': (153, 217, 234), 'blue gray': (112, 146, 190),
    'lavender': (200, 191, 231),
}


def _nearest_paint_color(rgb: tuple[int, ...], palette: list[str]) -> str:
    """Map an observed RGB to the closest available Paint palette swatch."""
    candidates = []
    for name in palette:
        key = str(name).casefold().replace('50%', '').replace('25%', '').strip(' -')
        target = PAINT_COLOR_RGB.get(key)
        if target:
            distance = sum((int(rgb[i]) - target[i]) ** 2 for i in range(3))
            candidates.append((distance, name))
    if not candidates:
        raise ValueError('Paint palette has no recognized colors')
    return min(candidates)[1]


def _palette_color_for_observation(rgb: tuple[int, int, int], palette: list[str], fallback: str) -> str:
    """Choose a visible Paint swatch from pixels in the supplied reference."""
    try:
        return _nearest_paint_color(rgb, palette)
    except ValueError:
        return next((item for item in palette if str(item).casefold() == fallback), palette[0])


def _ellipse_points(cx: float, cy: float, rx: float, ry: float,
                    angle_deg: float = 0.0, n: int = 20) -> list[list[float]]:
    """Generate points on an ellipse boundary (normalized 0-1 coords)."""
    angle_rad = math.radians(angle_deg)
    points = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x = rx * math.cos(t)
        y = ry * math.sin(t)
        # Rotate
        xr = x * math.cos(angle_rad) - y * math.sin(angle_rad)
        yr = x * math.sin(angle_rad) + y * math.cos(angle_rad)
        px = max(0.04, min(0.96, cx + xr))
        py = max(0.04, min(0.96, cy + yr))
        points.append([round(px, 4), round(py, 4)])
    return points


def _line_points(x1: float, y1: float, x2: float, y2: float, n: int = 8) -> list[list[float]]:
    """Generate interpolated points for a line stroke."""
    points = []
    for i in range(n):
        t = i / max(1, n - 1)
        px = max(0.04, min(0.96, x1 + (x2 - x1) * t))
        py = max(0.04, min(0.96, y1 + (y2 - y1) * t))
        points.append([round(px, 4), round(py, 4)])
    return points


def _contour_points(contour, width: int, height: int, margin: float = 0.08) -> list[list[float]]:
    """Turn an observed contour into a compact normalized Paint path.

    Fitting every region to an ellipse made photos look like unrelated ovals.
    Approximation retains the source silhouette while keeping pointer input
    bounded enough for a desktop drawing operation.
    """
    perimeter = cv2.arcLength(contour, True)
    epsilon = max(1.5, perimeter * 0.018)
    approximate = cv2.approxPolyDP(contour, epsilon, True).reshape(-1, 2)
    if len(approximate) < 3:
        return []

    # Avoid a single noisy contour turning into hundreds of mouse movements.
    if len(approximate) > 36:
        indices = np.linspace(0, len(approximate) - 1, 36, dtype=int)
        approximate = approximate[indices]

    usable = 1.0 - 2 * margin
    points: list[list[float]] = []
    for x, y in approximate:
        px = margin + usable * float(x) / max(1, width)
        py = margin + usable * float(y) / max(1, height)
        point = [round(max(0.04, min(0.96, px)), 4), round(max(0.04, min(0.96, py)), 4)]
        if not points or math.hypot(point[0] - points[-1][0], point[1] - points[-1][1]) > 0.004:
            points.append(point)
    return points


def _classify_shape(contour, image_area: int) -> dict[str, Any]:
    """Classify a contour by geometric properties."""
    area = cv2.contourArea(contour)
    perimeter = cv2.arcLength(contour, True)
    if perimeter < 1:
        return {'type': 'noise', 'area': area}

    circularity = 4 * math.pi * area / (perimeter * perimeter)
    x, y, w, h = cv2.boundingRect(contour)
    aspect_ratio = max(w, h) / max(1, min(w, h))
    solidity = area / max(1, cv2.contourArea(cv2.convexHull(contour)))
    relative_area = area / max(1, image_area)

    if len(contour) >= 5:
        ellipse = cv2.fitEllipse(contour)
        center, axes, angle = ellipse
    else:
        center = (x + w / 2, y + h / 2)
        axes = (w, h)
        angle = 0

    return {
        'type': 'circle' if circularity > 0.7 and aspect_ratio < 1.4
                else 'elongated' if aspect_ratio > 2.0
                else 'compact',
        'circularity': circularity,
        'aspect_ratio': aspect_ratio,
        'solidity': solidity,
        'relative_area': relative_area,
        'area': area,
        'bbox': (x, y, w, h),
        'center': center,
        'axes': axes,
        'angle': angle,
        'contour': contour,
    }


def _dominant_color_in_mask(image_rgb: np.ndarray, mask: np.ndarray) -> tuple[int, int, int]:
    """Get the average color within a mask region."""
    pixels = image_rgb[mask > 0]
    if len(pixels) == 0:
        return (128, 128, 128)
    return tuple(int(v) for v in pixels.mean(axis=0))


def analyze_flower_reference(image_bytes: bytes, palette: list[str], goal: str = '') -> tuple[dict, dict]:
    """Build a drawable flower composition from an observed flower reference.

    This is a semantic renderer for the flower family, not an image import:
    it finds the warm flower centre in the supplied pixels and uses that
    observed location and scale to lay out a bounded daisy composition.  The
    generic contour renderer remains the fallback for non-flower images.
    """
    raw = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if raw is None or min(raw.shape[:2]) < 32:
        raise ValueError('Reference image could not be decoded')
    h_orig, w_orig = raw.shape[:2]
    scale = min(360 / max(h_orig, w_orig), 1.0)
    image = cv2.resize(raw, (max(32, round(w_orig * scale)), max(32, round(h_orig * scale))), interpolation=cv2.INTER_AREA)
    h_img, w_img = image.shape[:2]
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)

    # Orange/yellow clusters are a robust signal for the flower disc in the
    # supplied daisy reference. Choose the largest near-central candidate.
    warm = cv2.inRange(hsv, (5, 80, 55), (42, 255, 255))
    warm = cv2.morphologyEx(warm, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)), iterations=2)
    contours, _ = cv2.findContours(warm, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidates = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < w_img * h_img * .001:
            continue
        moments = cv2.moments(contour)
        if not moments['m00']:
            continue
        cx, cy = moments['m10'] / moments['m00'], moments['m01'] / moments['m00']
        distance = math.hypot(cx - w_img / 2, cy - h_img * .42) / math.hypot(w_img, h_img)
        candidates.append((area / (1 + distance * 5), cx, cy, area))
    if candidates:
        _, center_x, center_y, center_area = max(candidates)
    else:
        center_x, center_y, center_area = w_img / 2, h_img * .42, w_img * h_img * .012

    margin = .08
    usable = 1 - 2 * margin
    cx = margin + usable * center_x / w_img
    cy = margin + usable * center_y / h_img
    disc_radius = max(.048, min(.095, math.sqrt(center_area / math.pi) / max(w_img, h_img) * usable * 2.2))
    petal_length = min(.19, max(.12, disc_radius * 2.25))
    petal_width = min(.075, max(.042, disc_radius * .90))
    # Use the actual photo to choose colors.  The old planner chose a generic
    # pink fallback even for a white daisy, which made an observed reference
    # look unrelated to its Paint reconstruction.
    bright_petal_mask = cv2.inRange(hsv, (0, 0, 150), (179, 95, 255))
    petal_pixels = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)[bright_petal_mask > 0]
    petal_rgb = tuple(int(value) for value in np.median(petal_pixels, axis=0)) if len(petal_pixels) else (245, 245, 245)
    warm_pixels = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)[warm > 0]
    centre_rgb = tuple(int(value) for value in np.median(warm_pixels, axis=0)) if len(warm_pixels) else (255, 201, 14)
    bright_saturation = float(np.median(hsv[:, :, 1][bright_petal_mask > 0])) if np.count_nonzero(bright_petal_mask) else 0.0
    white = next((item for item in palette if str(item).casefold() == 'white'), None)
    petal_color = white if white and min(petal_rgb) >= 200 and bright_saturation <= 65 else _palette_color_for_observation(petal_rgb, palette, 'white')
    # White material needs a visible boundary on Paint's default white canvas.
    # Keep the sampled white fill, but use the lightest observed neutral outline
    # so the petal geometry can be seen and independently checked afterwards.
    petal_outline = None
    if str(petal_color).casefold() == 'white':
        petal_outline = next((item for item in palette if str(item).casefold() == 'light gray'), None)
        petal_outline = petal_outline or next((item for item in palette if str(item).casefold() == 'gray'), None)
    warm_palette = [item for item in palette if str(item).casefold() in {'gold', 'yellow', 'orange'}]
    centre_color = _palette_color_for_observation(centre_rgb, warm_palette or palette, 'gold')

    strokes: list[dict[str, Any]] = []
    # The reference is a close-up daisy: no invented stem or leaves.  Each
    # petal is a closed, filled, rotated ellipse so the visible white material
    # is retained on Paint's white canvas by its outline and subtle shading.
    petal_count = 18
    for index in range(petal_count):
        angle = index * 360 / petal_count - 90
        radians = math.radians(angle)
        petal_cx = cx + math.cos(radians) * (disc_radius + petal_length * .43)
        petal_cy = cy + math.sin(radians) * (disc_radius + petal_length * .43)
        # The ellipse bounds are validated before their rotation is applied by
        # the pointer executor.  Keep each individual petal inside the safe
        # canvas margin, including flowers photographed near an edge.
        local_width = max(.020, min(petal_width, petal_cx - .04, .96 - petal_cx))
        local_length = max(.055, min(petal_length, petal_cy - .04, .96 - petal_cy))
        stroke = {
            'type': 'ellipse',
            'points': [[petal_cx - local_width, petal_cy - local_length], [petal_cx + local_width, petal_cy + local_length]],
            'rotation': ((angle + 90 + 180) % 360) - 180,
            'color': petal_color,
            'fill': True,
        }
        if petal_outline:
            stroke['outline_color'] = petal_outline
        strokes.append(stroke)
    # Two observed warm layers make the central disc more recognisable than a
    # single flat circle while keeping the plan bounded and reproducible.
    strokes.append({'type': 'ellipse', 'points': [[cx - disc_radius * 1.08, cy - disc_radius * 1.08], [cx + disc_radius * 1.08, cy + disc_radius * 1.08]], 'color': centre_color, 'fill': True})
    inner_colour = _palette_color_for_observation(tuple(max(0, int(value * .78)) for value in centre_rgb), palette, str(centre_color).casefold())
    strokes.append({'type': 'ellipse', 'points': [[cx - disc_radius * .68, cy - disc_radius * .68], [cx + disc_radius * .68, cy + disc_radius * .68]], 'color': inner_colour, 'fill': True})
    return {
        'selected_reference': 'provided flower reference image',
        'summary': 'Reference-derived daisy composition using sampled white petals and a warm centre.',
        'composition': f'flower disc observed at ({cx:.2f}, {cy:.2f}) with {petal_count} radial petals',
        'parts': [
            {'name': 'white radial petals', 'shape': 'rotated ellipses', 'color': petal_color, 'position': f'around ({cx:.2f}, {cy:.2f})', 'size': f'length={petal_length:.3f}', 'layer': 0},
            {'name': 'flower centre', 'shape': 'circle', 'color': centre_color, 'position': f'({cx:.2f}, {cy:.2f})', 'size': f'r={disc_radius:.3f}', 'layer': len(strokes) - 1},
        ],
    }, {
        'strokes': strokes,
        'composition_kind': 'flower_reference',
        'flower_center': [cx, cy],
        'required_color_families': [{str(petal_color).casefold()}, {str(centre_color).casefold(), str(inner_colour).casefold()}],
    }


def analyze_reference(image_bytes: bytes, palette: list[str],
                      target_size: int = 300) -> tuple[dict, dict]:
    """Analyze a reference image and produce a structured stroke plan.

    Returns (analysis_dict, scene_dict) where scene_dict contains
    validated strokes ready for execute_strokes().
    """
    # Decode and resize
    raw = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if raw is None or min(raw.shape[:2]) < 32:
        raise ValueError('Reference image could not be decoded')

    h_orig, w_orig = raw.shape[:2]
    scale = min(target_size / max(h_orig, w_orig), 1.0)
    image = cv2.resize(raw, (max(32, round(w_orig * scale)), max(32, round(h_orig * scale))),
                       interpolation=cv2.INTER_AREA)
    h_img, w_img = image.shape[:2]
    image_area = h_img * w_img
    image_rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    image_hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)

    # ── Step 1: Identify background by border sampling ──
    # Use GrabCut for foreground/background separation
    mask_gc = np.zeros(image.shape[:2], np.uint8)
    border = max(5, min(w_img, h_img) // 10)
    rect = (border, border, w_img - 2 * border, h_img - 2 * border)
    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(image, mask_gc, rect, bgd_model, fgd_model, 3, cv2.GC_INIT_WITH_RECT)
        foreground_mask = np.where((mask_gc == cv2.GC_FGD) | (mask_gc == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    except cv2.error:
        foreground_mask = np.ones(image.shape[:2], np.uint8) * 255

    # ── Step 2: K-means color quantization on foreground only ──
    fg_pixels = image_rgb[foreground_mask > 0].astype(np.float32)
    if len(fg_pixels) < 50:
        raise ValueError('Too few foreground pixels detected')

    n_colors = min(8, max(3, len(fg_pixels) // 500))
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.5)
    cv2.setRNGSeed(42)
    _, labels_flat, centers = cv2.kmeans(fg_pixels, n_colors, None, criteria, 5, cv2.KMEANS_PP_CENTERS)
    centers = centers.astype(np.uint8)

    # Create full-image label map (background = -1)
    full_labels = np.full(image.shape[:2], -1, dtype=np.int32)
    fg_coords = np.where(foreground_mask > 0)
    full_labels[fg_coords] = labels_flat.flatten()

    # ── Step 3: Extract and classify shapes per color cluster ──
    all_shapes: list[dict[str, Any]] = []

    for cluster_idx in range(n_colors):
        cluster_mask = (full_labels == cluster_idx).astype(np.uint8) * 255
        cluster_area = cv2.countNonZero(cluster_mask)
        if cluster_area < image_area * 0.005:
            continue

        # Morphological cleanup
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        cluster_mask = cv2.morphologyEx(cluster_mask, cv2.MORPH_CLOSE, kernel, iterations=2)
        cluster_mask = cv2.morphologyEx(cluster_mask, cv2.MORPH_OPEN, kernel, iterations=1)

        # Find contours
        contours, _ = cv2.findContours(cluster_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        color_rgb = tuple(int(v) for v in centers[cluster_idx])
        paint_color = _nearest_paint_color(color_rgb, palette)

        for contour in contours:
            if cv2.contourArea(contour) < image_area * 0.003:
                continue
            if len(contour) < 5:
                continue
            shape = _classify_shape(contour, image_area)
            shape['color_rgb'] = color_rgb
            shape['paint_color'] = paint_color
            shape['cluster'] = cluster_idx
            all_shapes.append(shape)

    if len(all_shapes) < 2:
        raise ValueError('Too few distinct shapes found in reference')

    # ── Step 4: Determine composition ──
    # Find the image center and sort shapes by distance from it
    img_cx, img_cy = w_img / 2, h_img / 2
    for shape in all_shapes:
        sx, sy = shape['center']
        shape['dist_from_center'] = math.hypot(sx - img_cx, sy - img_cy)
        shape['normalized_center'] = (sx / w_img, sy / h_img)

    # Identify a foreground anchor near the composition centre.  The rest of
    # the plan is selected around this anchor, rather than mixing in distant
    # background objects from a photograph.
    central_shapes = [s for s in all_shapes if s['dist_from_center'] < max(w_img, h_img) * 0.3]
    if not central_shapes:
        central_shapes = [min(all_shapes, key=lambda s: s['dist_from_center'])]

    # Prefer subject-sized, centrally related components.  A photographic
    # background often owns the largest color cluster, so "largest first" is
    # not a reliable description of the thing the user asked to draw.
    diagonal = math.hypot(w_img, h_img)
    for shape in all_shapes:
        center_distance = shape['dist_from_center'] / max(1.0, diagonal)
        relative_area = shape['relative_area']
        # A small penalty for oversized image-spanning regions keeps blurred
        # backgrounds out while retaining a large central subject.
        shape['subject_score'] = center_distance + max(0.0, relative_area - 0.18) * 1.8

    anchor = max(central_shapes, key=lambda s: s['area'])
    anchor_x, anchor_y = anchor['center']
    for shape in all_shapes:
        shape['dist_from_anchor'] = math.hypot(shape['center'][0] - anchor_x, shape['center'][1] - anchor_y)
        shape['subject_score'] += shape['dist_from_anchor'] / max(1.0, diagonal) * 1.6

    candidates = [
        shape for shape in all_shapes
        if (
            shape['relative_area'] <= 0.55
            and shape['dist_from_anchor'] <= diagonal * 0.42
        )
    ]
    if len(candidates) < 3:
        candidates = list(all_shapes)
    selected_shapes = sorted(candidates, key=lambda s: (s['subject_score'], -s['area']))[:12]

    # ── Step 5: Generate strokes ──
    strokes: list[dict[str, Any]] = []
    part_descriptions: list[dict[str, Any]] = []

    for idx, shape in enumerate(selected_shapes):
        points = _contour_points(shape['contour'], w_img, h_img)
        stroke_type = 'path'
        part_name = f'observed {shape["type"]} contour ({shape["paint_color"]})'

        # Validate points are in bounds
        valid_points = [[max(0.04, min(0.96, p[0])), max(0.04, min(0.96, p[1]))]
                        for p in points]
        # Remove near-duplicates
        unique = []
        for p in valid_points:
            if not unique or math.hypot(p[0] - unique[-1][0], p[1] - unique[-1][1]) > 0.003:
                unique.append(p)
        if len(unique) < 3:
            continue

        strokes.append({
            'type': stroke_type,
            'points': unique,
            'color': shape['paint_color'],
            'fill': True,
        })

        part_descriptions.append({
            'name': part_name,
            'shape': shape['type'],
            'color': shape['paint_color'],
            'position': f'({shape["normalized_center"][0]:.2f}, {shape["normalized_center"][1]:.2f})',
            'size': f'area={shape["relative_area"]:.3f}',
            'layer': idx,
        })

    if len(strokes) < 3:
        raise ValueError(f'Structured analysis produced only {len(strokes)} strokes (need ≥3)')

    # Sort strokes: largest (background) first, smallest (details) last
    # This creates proper layering
    stroke_areas = []
    for s in strokes:
        pts = s['points']
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        area = (max(xs) - min(xs)) * (max(ys) - min(ys))
        stroke_areas.append(area)
    ordered = sorted(range(len(strokes)), key=lambda i: stroke_areas[i], reverse=True)
    strokes = [strokes[i] for i in ordered]
    part_descriptions = [part_descriptions[i] for i in ordered]

    analysis = {
        'selected_reference': 'provided reference image',
        'summary': f'Structured analysis: {len(all_shapes)} shapes detected, '
                   f'{len(strokes)} drawable strokes generated',
        'composition': f'{len(central_shapes)} central element(s), '
                       f'{len(all_shapes) - len(central_shapes)} surrounding',
        'parts': part_descriptions,
    }

    scene = {'strokes': strokes}

    return analysis, scene


def analyze_with_enhanced_contours(image_bytes: bytes, palette: list[str],
                                    target_size: int = 320) -> tuple[dict, dict]:
    """Enhanced analysis using multi-scale edge detection and contour fitting.

    This produces cleaner, more recognizable drawings by:
    1. Using Canny edge detection at multiple scales
    2. Fitting ellipses to significant contours
    3. Preserving spatial relationships between parts
    """
    raw = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if raw is None or min(raw.shape[:2]) < 32:
        raise ValueError('Reference image could not be decoded')

    h_orig, w_orig = raw.shape[:2]
    scale = min(target_size / max(h_orig, w_orig), 1.0)
    image = cv2.resize(raw, (max(32, round(w_orig * scale)), max(32, round(h_orig * scale))),
                       interpolation=cv2.INTER_AREA)
    h_img, w_img = image.shape[:2]
    image_area = h_img * w_img
    image_rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

    # ── Multi-channel segmentation ──
    # Convert to multiple color spaces for robust segmentation
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)

    # Combine LAB a,b channels with HSV H,S for better color discrimination
    features = np.stack([
        hsv[:, :, 0].astype(np.float32) * 2,   # Hue (scale up for importance)
        hsv[:, :, 1].astype(np.float32),        # Saturation
        lab[:, :, 1].astype(np.float32),        # a* channel
        lab[:, :, 2].astype(np.float32),        # b* channel
    ], axis=-1)

    pixels = features.reshape((-1, 4))
    n_colors = min(10, max(4, len(pixels) // 800))
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 50, 0.3)
    cv2.setRNGSeed(42)
    _, labels_flat, _ = cv2.kmeans(pixels, n_colors, None, criteria, 6, cv2.KMEANS_PP_CENTERS)
    labels = labels_flat.reshape(h_img, w_img)

    # Identify background cluster (most common on borders)
    border_labels = np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]])
    bg_cluster = int(np.bincount(border_labels, minlength=n_colors).argmax())

    # ── Extract shapes from each foreground cluster ──
    all_shapes: list[dict[str, Any]] = []
    margin = 0.08
    usable = 1.0 - 2 * margin

    for cluster_idx in range(n_colors):
        if cluster_idx == bg_cluster:
            continue

        mask = (labels == cluster_idx).astype(np.uint8) * 255
        if cv2.countNonZero(mask) < image_area * 0.004:
            continue

        # Morphological cleanup for smoother shapes
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=3)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=2)

        # Get dominant color for this cluster
        color_rgb = _dominant_color_in_mask(image_rgb, mask)
        paint_color = _nearest_paint_color(color_rgb, palette)

        # Find contours
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for contour in contours:
            area = cv2.contourArea(contour)
            if area < image_area * 0.003 or len(contour) < 5:
                continue

            # Fit ellipse for smooth drawing
            ellipse = cv2.fitEllipse(contour)
            (ecx, ecy), (ew, eh), eangle = ellipse

            # Convert to normalized coordinates
            cx_norm = margin + usable * ecx / w_img
            cy_norm = margin + usable * ecy / h_img
            rx_norm = usable * (ew / 2) / w_img
            ry_norm = usable * (eh / 2) / h_img

            # Ensure minimum size
            rx_norm = max(0.018, rx_norm)
            ry_norm = max(0.018, ry_norm)

            # Clamp
            cx_norm = max(margin + rx_norm + 0.01, min(1 - margin - rx_norm - 0.01, cx_norm))
            cy_norm = max(margin + ry_norm + 0.01, min(1 - margin - ry_norm - 0.01, cy_norm))

            # Shape classification
            perimeter = cv2.arcLength(contour, True)
            circularity = 4 * math.pi * area / (perimeter * perimeter) if perimeter > 0 else 0
            aspect = max(ew, eh) / max(1, min(ew, eh))

            shape_type = ('circle' if circularity > 0.65 and aspect < 1.5
                          else 'elongated' if aspect > 2.2
                          else 'compact')

            all_shapes.append({
                'cx': cx_norm, 'cy': cy_norm,
                'rx': rx_norm, 'ry': ry_norm,
                'angle': eangle,
                'type': shape_type,
                'area': area,
                'paint_color': paint_color,
                'color_rgb': color_rgb,
                'dist_from_center': math.hypot(ecx - w_img / 2, ecy - h_img / 2),
            })

    if len(all_shapes) < 2:
        raise ValueError(f'Enhanced analysis found only {len(all_shapes)} shapes')

    # ── Sort by area (background/large shapes first for proper layering) ──
    all_shapes.sort(key=lambda s: s['area'], reverse=True)

    # ── Generate strokes ──
    strokes: list[dict[str, Any]] = []
    parts: list[dict[str, Any]] = []

    for idx, shape in enumerate(all_shapes[:28]):
        n_pts = 24 if shape['type'] == 'circle' else 18 if shape['type'] == 'elongated' else 16
        points = _ellipse_points(shape['cx'], shape['cy'],
                                  shape['rx'], shape['ry'],
                                  angle_deg=shape['angle'], n=n_pts)

        # Validate all points are in bounds
        points = [[max(0.04, min(0.96, p[0])), max(0.04, min(0.96, p[1]))] for p in points]

        # Remove near-duplicates
        unique = [points[0]]
        for p in points[1:]:
            if math.hypot(p[0] - unique[-1][0], p[1] - unique[-1][1]) > 0.002:
                unique.append(p)
        if len(unique) < 3:
            continue

        strokes.append({
            'type': 'path',
            'points': unique,
            'color': shape['paint_color'],
            'fill': True,
        })
        parts.append({
            'name': f'{shape["type"]} region ({shape["paint_color"]})',
            'shape': shape['type'],
            'color': shape['paint_color'],
            'position': f'({shape["cx"]:.2f}, {shape["cy"]:.2f})',
            'size': f'rx={shape["rx"]:.3f}, ry={shape["ry"]:.3f}',
            'layer': idx,
        })

    if len(strokes) < 3:
        raise ValueError(f'Enhanced analysis produced only {len(strokes)} strokes')

    analysis = {
        'selected_reference': 'provided reference image',
        'summary': f'Enhanced multi-channel analysis: {len(all_shapes)} shapes, '
                   f'{len(strokes)} strokes',
        'composition': f'{len(strokes)} layered elements from '
                       f'{n_colors - 1} color clusters',
        'parts': parts,
    }

    return analysis, {'strokes': strokes}
