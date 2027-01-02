"""Orthographic mannequin references. All lengths are fractions of standing height."""
from dataclasses import dataclass, replace

import numpy as np
import torch
from scipy.interpolate import PchipInterpolator

from .studio_traits import STATURES

# Artistic presets, independent of gender. Columns are shoulder, ribcage,
# waist, pelvic and upper arm spans. A named regional choice overrides build.
_BUILDS = {
    "slim":      (.218, .139, .115, .187, .041),
    "average":   (.232, .157, .139, .201, .046),
    "full":      (.245, .177, .166, .222, .052),
    "heavy":     (.265, .206, .196, .250, .063),
    "hourglass": (.232, .158, .108, .222, .045),
}
_BREADTHS = ("very narrow", "narrow", "medium", "broad", "very broad")
_RIBS = dict(zip(_BREADTHS, (.119, .137, .157, .177, .197), strict=True))
_HIPS = dict(zip(_BREADTHS, (.158, .179, .201, .230, .258), strict=True))
_CHEST = {"flat": 0, "very small": .14, "small": .28, "medium": .43, "large": .58,
          "very large": .72, "huge": .86, "very huge": 1.0}
_REAR = {"very small": .12, "small": .29, "medium": .48, "large": .70, "very large": .94}
_MUSCLE = {"very low": -.006, "low": -.003, "medium": 0, "high": .006, "very high": .012}


@dataclass(frozen=True)
class Proportions:
    shoulders: float
    ribs: float
    waist: float
    hips: float
    arm: float
    thigh: float
    chest_depth: float
    rear_depth: float

    @property
    def reach(self):
        # Keep a gap beside the hip even for broad builds. Include both hands.
        return max(self.shoulders * .64, self.hips / 2 + self.arm * .84) + .026

    @property
    def chest_span(self):
        """Combined frontal projection, bounded by the build's shoulder span."""
        if not self.chest_depth:
            return 0.
        return min(self.ribs * (.42 + 1.26 * self.chest_depth),
                   self.shoulders * (.50 + .64 * self.chest_depth))


def proportions(build, muscularity, breast_size, chest_breadth, hip_width, buttock_size):
    shoulders, ribs, waist, hips, arm = _BUILDS.get(build, _BUILDS["average"])
    ribs = _RIBS.get(chest_breadth, ribs)
    hips = _HIPS.get(hip_width, hips)
    muscle = _MUSCLE.get(muscularity, 0)
    shoulders = max(shoulders + muscle, ribs + .050)
    thigh = min(hips * .47 - .008, hips * .31 + arm * .62 + muscle * .28)
    return Proportions(shoulders, ribs, waist, hips, arm + muscle * .55, thigh,
                       _CHEST.get(breast_size, .22), _REAR.get(buttock_size, .42))


def _panel(width, height, scale, shape, *, rear=False, arm_offset, stature=None):
    """Draw a continuous outline with shaded cross sections, viewed from either side."""
    x = (np.arange(width, dtype=np.float32)[None, :] + .5 - width / 2) / scale
    y = (np.arange(height, dtype=np.float32)[:, None] + .5 - (height - scale) / 2) / scale
    head_scale = 1.
    if stature:
        # Sample every contour and its shading on the same anatomical axis. Anchor
        # the crown and feet so changing stature never zooms or crops the figure.
        landmarks = [0., stature.chin, stature.waist, stature.hips, stature.knees, .954, 1.]
        source_y = PchipInterpolator(landmarks, [0., .114, .337, .490, .690, .954, 1.])
        inside = (y >= 0) & (y <= 1)
        y[inside] = source_y(y[inside])
        head_scale = stature.chin / .114
    u = np.abs(x)
    canvas = np.full((height, width), .945, np.float32)

    def curve(t, values):
        return PchipInterpolator(t, values)(np.clip(y, t[0], t[-1])).astype(np.float32)

    def surface(points, *, paired=False, shading=0.0):
        # Interpolate left and right contour landmarks along the vertical axis.
        ys, left, right = zip(*points, strict=True)
        region = slice(*np.searchsorted(y[:, 0], [ys[0], ys[-1]]))
        lo = curve(ys, left)[region]
        hi = curve(ys, right)[region]
        coord = u if paired else x
        edge = np.minimum(coord - lo, hi - coord)
        coverage = np.clip(edge * scale + .5, 0, 1)
        normal = np.clip((2 * coord - hi - lo) / np.maximum(hi - lo, .0001), -1, 1)
        light = .39 + .25 * np.sqrt(1 - normal**2) - .055 * normal * (np.sign(x) if paired else 1)
        if isinstance(shading, np.ndarray):
            light += shading[region]
        canvas[region] += coverage * (np.clip(light, .24, .79) - canvas[region])

    def relief(cx, cy, rx, ry):
        # Use interior shadows to describe depth without displacing either outer edge.
        radial = ((u - cx) / rx)**2 + ((y - cy) / ry)**2
        return np.maximum(0, 1 - radial) * (.038 - .43 * (y - cy) / ry - .07 * (u - cx) / rx)

    hip, rib, shoulder = shape.hips / 2, shape.ribs / 2, shape.shoulders / 2
    waist, arm, thigh = shape.waist / 2, shape.arm, shape.thigh
    knee = hip * .45
    wrist = shape.reach - .026 + arm_offset
    # One shared leg profile. The outer hip continues into the thigh at y=.49.
    legs = [(.452, -.003, hip * .96), (.49, -.001, hip), (.53, .004, hip * .98),
             (.566, .008, thigh + .008), (.654, knee - .032, knee + .035),
             (.69, knee - .029, knee + .030), (.75, knee - .027, knee + .031),
             (.866, knee - .013, knee + .020), (.918, knee - .010, knee + .017),
             (.941, knee - .014, knee + .020), (.954, knee - .013, knee + .018)]
    if rear:
        legs.extend([(.975, knee - .018, knee + .036), (.99, knee - .016, knee + .022),
                     (1., knee - .008, knee + .014)])
    else:
        legs.extend([(.983, knee - .020, knee + .033), (.993, knee - .018, knee + .029),
                     (1., knee - .012, knee + .016)])
    surface(legs, paired=True, shading=relief(knee, .67, .023, .033) * (-.26 if rear else .44))
    elbow = (shoulder + wrist + arm_offset) / 2
    surface([(.154, shoulder - arm * .63, shoulder - arm * .52),
             (.182, shoulder - arm + arm_offset * .20, shoulder * .965 + arm_offset * .25),
             (.218, shoulder - arm + arm_offset * .60, shoulder + arm_offset * .60),
             (.272, max(rib + .006, shoulder - arm * .78) + arm_offset, shoulder + .009 + arm_offset),
             (.322, elbow - arm * .51, elbow + arm * .27),
             (.365, elbow - arm * .38, elbow + arm * .61),
             (.452, wrist - .011, wrist + .013), (.483, wrist - .012, wrist + .020),
             (.502, wrist - .010, wrist + .021), (.512, wrist - .007, wrist + .018)], paired=True)
    # A relaxed, slightly inward-curving hand, seen from its outer edge.
    surface([(.462, wrist - .009, wrist), (.484, wrist - .018, wrist - .005),
             (.508, wrist - .020, wrist - .011), (.519, wrist - .016, wrist - .013)], paired=True)
    for i, tip in enumerate((.546, .553, .549, .539)):
        base = wrist - .006 + .0076 * i
        surface([(.504, base - .004, base + .004), (.517, base - .004, base + .004),
                 (tip - .005, base - .009, base - .003), (tip, base - .009, base - .006)], paired=True)
    # The ribcage, pelvis and waist are identical in both views.
    spans = [(.078, .024), (.118, .024), (.133, .036), (.154, shoulder * .80),
             (.164, shoulder * .855), (.186, shoulder * .82), (.226, rib * 1.065),
             (.278, rib), (.337, waist), (.378, waist * .7 + hip * .3),
             (.448, hip * .945), (.490, hip), (.509, hip * .992)]
    if rear:
        shade = relief(hip * .47, .463, hip * .55, .058) * shape.rear_depth
        shade += .28 * relief(rib * .58, .202, rib * .55, .058)
    else:
        shade = .18 * relief(rib * .52, .16, rib * .62, .012)
    # Blend the lower end of the trunk smoothly into the upper legs.
    fade = np.clip((y - .475) / .034, 0, 1)
    lower = canvas.copy()
    surface([(t, -r, r) for t, r in spans], shading=shade)
    canvas += fade * (lower - canvas)
    if not rear and shape.chest_depth:
        # Draw the cast over the chest wall, including the part that projects
        # beyond the ribs. Both the front and its crop use these same landmarks.
        depth = shape.chest_depth
        radius = shape.chest_span / 4
        cy, ry = .222 + .033 * depth, .022 + .055 * depth
        region = slice(*np.searchsorted(y[:, 0], [cy - ry, cy + ry]))
        dy = (y[region] - cy) / ry
        dx = (u - radius) / radius
        radial = 1 - dx**2 - dy**2
        # Blend the upper arc into the shoulders and keep the lower edge distinct.
        blend = np.clip((dy + 1) / .95, 0, 1)
        opacity = np.clip(radial * radius * scale / 3, 0, 1) * blend**2 * (3 - 2 * blend)
        normal = np.sqrt(np.maximum(radial, 0))
        value = .39 + .27 * normal - .055 * dx * np.sign(x) - .105 * dy
        canvas[region] += min(1., depth * 2) * opacity * (value - canvas[region])
    head = [(0., .004), (.005, .020), (.020, .034), (.046, .040), (.071, .039),
            (.094, .033), (.110, .022 if rear else .017), (.114, .008)]
    surface([(t, -r * head_scale, r * head_scale) for t, r in head], shading=-.12 * ((y - .04) / .08))
    return canvas


def render_views(width, height, attributes):
    """Two independent, identically scaled full-resolution Studio guides."""
    shape = proportions(**{key: attributes[key] for key in
                          ("build", "muscularity", "breast_size", "chest_breadth", "hip_width", "buttock_size")})
    # Leave background on either side of the torso. Use the same stance and
    # scale across all chest sizes, including the matching rear reference.
    widest = replace(shape, chest_depth=1.).chest_span
    offset = max(0., (widest - shape.shoulders) / 2 + shape.arm + .010)
    scale = min(height * .92, width * .46 / (shape.reach + offset))
    stature = STATURES.get(attributes.get("body_height"))
    for rear in (False, True):
        panel = _panel(width, height, scale, shape, rear=rear, arm_offset=offset, stature=stature)
        yield torch.from_numpy(panel)[None, :, :, None].expand(-1, -1, -1, 3).contiguous()
