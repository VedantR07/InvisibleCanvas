"""Biology (brain.md D104, D105): the human body from BodyParts3D (CC BY 4.0, credited; built from the same archive
as the heart by `virtual-lab --build-models` into models/vlab/): the heart (now beating, its blood flowing), the brain,
the lungs, the digestive and urinary systems, the eye and the skeleton. Each model: BodyParts3D's named parts grouped
into at most 16 structures (`BUILD`: the most specific first, "*" the rest), fact cards written here, an animation.

- The heart: the atria then the ventricles contract (one beat every `BEAT_S`, slowed down); oxygen-poor blood (blue)
  flows from the venae cavae through the right side to the pulmonary trunk, oxygen-rich blood (red) from the pulmonary
  veins through the left side to the aorta. It opens see-through, so the blood shows.
- The brain: its lobes drawn apart and back (an exploded view). The lungs: breathing in and out with the diaphragm.
  The digestive system: a mouthful of food on its way. The urinary system: urine down the ureters, the bladder
  filling. The eye: light rays focused by the cornea and the lens onto the back of the eye. The skeleton: turning.
- Paths and moving dots are made from the parts' own positions when a model is loaded (`_CACHE`)."""

from __future__ import annotations

import math

import numpy as np

from .. import shapes as sh
from ..catalog import HEART, HEART_CREDIT, LabModel, Scene, Structure
from .chemistry import atoms_mesh, bonds_mesh

TAU = 2 * math.pi
CREDIT = HEART_CREDIT.replace("Heart model", "Model")
_CACHE: dict = {}


def _centroids(parts: dict) -> dict:
    return {pid: np.asarray(v, np.float64)[np.unique(f)].mean(axis=0) for pid, (v, n, f) in parts.items()}


def _loader(model_id: str, extra=None):
    """make(path): the built file's parts (+ `extra(parts)`: made-in-code parts such as moving dots); its parts'
    centres kept for the animation."""
    def make(path):
        from ..renderer import load_parts
        parts = load_parts(path)
        _CACHE[model_id] = {"centre": _centroids(parts), "parts": parts}
        if extra is not None:
            parts.update(extra(parts))
        return parts
    return make


def _along(path, u: float, segment: bool = False):
    """The point a fraction u (0..1) of the way along a polyline (and, with `segment`, which segment it is on)."""
    p = np.asarray(path, np.float64)
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    total = seg.sum() or 1.0
    d = (u % 1.0) * total
    for k, s in enumerate(seg):
        if d <= s or k == len(seg) - 1:
            at = p[k] + (p[k + 1] - p[k]) * (min(d / s, 1.0) if s else 0.0)
            return (at, k) if segment else at
        d -= s
    return (p[-1], len(p) - 2) if segment else p[-1]


def centreline(v, n: int = 8, axis: int = 1) -> list:
    """A tube's middle, from its top down: `n` slices of equal height along `axis`, each slice's centre (equal
    heights, not equal numbers of points: live, the ureter's points crowd at its top, and long slices' centres fell
    beside the tube); within a slice only the points next to the last centre (a slice catching two bits of mesh)."""
    v = np.asarray(v, np.float64)
    edges = np.linspace(v[:, axis].max(), v[:, axis].min(), n + 1)
    across = [k for k in range(3) if k != axis]
    out = []
    for hi, lo in zip(edges, edges[1:]):
        band = v[(v[:, axis] <= hi) & (v[:, axis] >= lo)]
        if not len(band):
            continue
        if out:
            d = np.linalg.norm(band[:, across] - out[-1][across], axis=1)
            band = band[d <= d.min() + 0.02]
        out.append(band.mean(axis=0))
    return out


def _dots(paths, t: float, period: float, per_path: int, r: float):
    pts = [_along(path, t / period + k / per_path) for path in paths for k in range(per_path)]
    return atoms_mesh(pts, [r] * len(pts))


# -- the heart: beating, its blood flowing -----------------------------------------------------------------------------

BEAT_S = 1.5                         # one beat at 1x (a resting heart: about 0.85 s)
FLOW_S = 4.5
POOR_PATH = ("superior_vena_cava", "right_atrium", "tricuspid_valve", "right_ventricle", "pulmonary_valve",
             "pulmonary_trunk")
RICH_PATH = ("pulmonary_veins", "left_atrium", "mitral_valve", "left_ventricle", "aortic_valve", "aorta")


def _heart_extra(parts):
    return {"blood_poor": atoms_mesh([(0, 0, 0)], [0.001]), "blood_rich": atoms_mesh([(0, 0, 0)], [0.001])}


def _heart_scene(t: float) -> Scene:
    cache = _CACHE.get("heart")
    if cache is None:
        return Scene()
    c = cache["centre"]
    phase = (t / BEAT_S) % 1.0
    atria = 0.07 * math.sin(math.pi * phase / 0.18) if phase < 0.18 else 0.0
    ventricles = 0.08 * math.sin(math.pi * (phase - 0.18) / 0.37) if 0.18 <= phase < 0.55 else 0.0
    poses = {}
    for pid, squeeze in (("right_atrium", atria), ("left_atrium", atria), ("right_ventricle", ventricles),
                         ("left_ventricle", ventricles)):
        if pid in c:
            poses[pid] = sh.about(sh.scale(1 - squeeze), c[pid])
    caption = ("The atria contract, pushing blood through the tricuspid and mitral valves into the ventricles."
               if phase < 0.18 else
               "The ventricles contract: the tricuspid and mitral valves shut ('lub'); blood leaves through the "
               "pulmonary and aortic valves." if phase < 0.55 else
               "The heart relaxes: the pulmonary and aortic valves shut ('dub') and the chambers fill again.")
    poor = [c[p] for p in POOR_PATH if p in c]
    rich = [c[p] for p in RICH_PATH if p in c]
    geometry = {}
    if len(poor) > 1 and len(rich) > 1:
        geometry = {"blood_poor": _dots([poor], t, FLOW_S, 4, 0.016), "blood_rich": _dots([rich], t, FLOW_S, 4, 0.016)}
    return Scene(poses=poses, geometry=geometry, caption=caption, emissive=frozenset({"blood_poor", "blood_rich"}))


HEART_LIVE = LabModel(
    id=HEART.id, name=HEART.name, subject="biology", blurb="Beating, its blood flowing: four chambers, four valves, "
    "the great vessels", structures=HEART.structures + (
        Structure("blood_poor", "Oxygen-poor blood", (60, 110, 250), "The right side's path",
                  "From the body into the right atrium, through the tricuspid valve, the right ventricle and the "
                  "pulmonary valve to the lungs, to collect oxygen."),
        Structure("blood_rich", "Oxygen-rich blood", (240, 60, 60), "The left side's path",
                  "Back from the lungs into the left atrium, through the mitral valve, the left ventricle and the "
                  "aortic valve into the aorta, to the whole body.")),
    credit=HEART.credit, file=HEART.file, make=_loader("heart", _heart_extra), animation=_heart_scene,
    see_inside=HEART.see_inside, inside_at_start=True)

# -- the brain -----------------------------------------------------------------------------------------------------------

LOBES = ("frontal_lobe", "parietal_lobe", "temporal_lobe", "occipital_lobe", "cerebellum")


def _brain_scene(t: float) -> Scene:
    cache = _CACHE.get("brain")
    if cache is None:
        return Scene()
    c = cache["centre"]
    middle = np.mean(np.vstack(list(c.values())), axis=0)
    apart = 0.11 * (0.5 - 0.5 * math.cos(TAU * t / 8.0))
    poses = {}
    for pid in LOBES:
        if pid in c:
            d = c[pid] - middle
            d = d / max(np.linalg.norm(d), 1e-9)
            poses[pid] = sh.translate(*(d * apart))
    return Scene(poses=poses, caption="An exploded view: the lobes drawn apart to show each one, and the parts "
                                      "inside.")


BRAIN = LabModel(
    id="brain", name="Human Brain", subject="biology", blurb="Its lobes, the cerebellum, the brainstem and the parts "
    "deep inside", file="brain.npz", make=_loader("brain"), animation=_brain_scene, credit=CREDIT,
    see_inside=("frontal_lobe", "parietal_lobe", "temporal_lobe", "occipital_lobe"), view=(-0.6, 0.15, 1.05),
    structures=(
        Structure("frontal_lobe", "Frontal lobes", (236, 150, 120), "Cerebrum",
                  "At the front: planning, decisions, personality and speech (Broca's area, usually on the left); "
                  "the motor cortex at its back moves the body."),
        Structure("parietal_lobe", "Parietal lobes", (240, 200, 110), "Cerebrum",
                  "Behind the frontal lobes: touch, temperature and pain (the sensory cortex), and knowing where "
                  "the body is."),
        Structure("temporal_lobe", "Temporal lobes", (130, 190, 140), "Cerebrum",
                  "At the sides, above the ears: hearing, understanding language (Wernicke's area) and memory."),
        Structure("occipital_lobe", "Occipital lobes", (120, 160, 230), "Cerebrum",
                  "At the back: vision. What the eyes see is turned into images here."),
        Structure("limbic_lobe", "Limbic lobes", (200, 130, 210), "Emotion and memory",
                  "The cingulate gyrus and hippocampus, on the inner side of each half: emotions and forming new "
                  "memories."),
        Structure("insula", "Insula", (230, 120, 160), "Hidden cortex",
                  "Folded inside each side: taste, and feelings from inside the body such as hunger and the "
                  "heartbeat."),
        Structure("cerebellum", "Cerebellum", (150, 120, 200), "The little brain",
                  "Under the back of the cerebrum: balance, posture and smooth, coordinated movement."),
        Structure("brainstem", "Brainstem", (210, 160, 140), "Midbrain, pons, medulla",
                  "Joins the brain to the spinal cord and runs breathing, heart rate and swallowing without our "
                  "thinking."),
        Structure("diencephalon", "Thalamus and hypothalamus", (240, 170, 80), "Deep in the middle",
                  "The thalamus relays the senses to the cortex; the hypothalamus controls body temperature, hunger "
                  "and thirst, and the pituitary gland's hormones."),
        Structure("ventricles", "Ventricles", (90, 170, 230), "Fluid spaces",
                  "Four connected spaces of cerebrospinal fluid, which cushions the brain and carries nutrients."),
        Structure("deep", "White matter and deep nuclei", (226, 220, 206), "Connections",
                  "Nerve fibres (white matter) linking the parts of the brain, and deep groups of nerve cells that "
                  "help control movement."),
    ),
)

# -- the lungs ---------------------------------------------------------------------------------------------------------

LUNG_PARTS = ("bronchi", "arteries", "veins", "vessels_other", "right_lung", "left_lung")
BREATH_S = 5.0
HILUM = 0.05                        # points this near the middle (the trachea) are left out of the outlines


def outline(points, rings: int = 30, segments: int = 44, cone: float = 0.95, smooth: int = 5, pad: float = 1.06):
    """A smooth closed surface round a cloud of points: a sphere whose radius in each direction (from the cloud's
    middle) reaches the farthest point within ~18 degrees of it, smoothed (star-shaped, so the hollow facing the
    heart is kept, unlike a convex hull's flat side)."""
    from ..build import normals
    p = np.asarray(points, np.float64)
    if len(p) > 6000:
        p = p[:: len(p) // 6000 + 1]
    c = (p.min(0) + p.max(0)) / 2
    q = p - c
    d = np.maximum(np.linalg.norm(q, axis=1), 1e-9)
    _, dirs, f = sh.sphere((0, 0, 0), 1.0, rings, segments)
    near = (dirs.astype(np.float64) @ (q / d[:, None]).T) > cone
    r = np.where(near, d[None, :], 0.0).max(axis=1).reshape(rings + 1, segments + 1)
    r[r == 0] = r[r > 0].mean() if (r > 0).any() else 0.1
    for _ in range(smooth):
        ring = r[:, :-1]
        ring = (2 * ring + np.roll(ring, 1, 1) + np.roll(ring, -1, 1)) / 4
        ring[1:-1] = (2 * ring[1:-1] + ring[:-2] + ring[2:]) / 4
        ring[0], ring[-1] = ring[0].mean(), ring[-1].mean()           # the poles: one point each
        r = np.concatenate([ring, ring[:, :1]], axis=1)                # the seam: the same as the first column
    v = (c + dirs * (r.reshape(-1, 1) * pad)).astype(np.float32)
    n = normals(v, f)
    flat = np.linalg.norm(n, axis=1) < 0.5          # the poles' repeated points touch only zero-area triangles
    n[flat] = dirs[flat]
    return v, n, f


def _lungs_extra(parts):
    """The outline of each lung, round its own airways and vessels (BodyParts3D has no lung surface)."""
    pts = np.vstack([np.asarray(parts[p][0]) for p in ("bronchi", "arteries", "veins") if p in parts])
    mid = float(np.asarray(parts["trachea"][0])[:, 0].mean()) if "trachea" in parts else 0.0
    out = {}
    for pid, side in (("right_lung", pts[:, 0] < mid - HILUM), ("left_lung", pts[:, 0] > mid + HILUM)):
        if side.sum() > 50:
            out[pid] = outline(pts[side])
    return out


def _lungs_scene(t: float) -> Scene:
    cache = _CACHE.get("lungs")
    if cache is None:
        return Scene()
    c = cache["centre"]
    b = 0.5 - 0.5 * math.cos(TAU * t / BREATH_S)
    pivot = c.get("trachea", np.zeros(3))
    grow = sh.about(sh.scale(1 + 0.05 * b, 1 + 0.07 * b, 1 + 0.06 * b), pivot)
    poses = {pid: grow for pid in LUNG_PARTS}
    if "diaphragm" in c:
        poses["diaphragm"] = sh.translate(0, -0.05 * b, 0) @ sh.about(sh.scale(1, 1 - 0.2 * b, 1), c["diaphragm"])
    breathing_in = math.sin(TAU * t / BREATH_S) > 0
    return Scene(poses=poses, caption=("Breathing in: the diaphragm contracts and moves down, the chest grows and air "
                                       "rushes in." if breathing_in else
                                       "Breathing out: the diaphragm relaxes and rises, and air is pushed out."))


LUNGS = LabModel(
    id="lungs", name="Lungs and Breathing", subject="biology", blurb="The airways, the lungs' blood vessels and the "
    "diaphragm, breathing in and out", file="lungs.npz", make=_loader("lungs", _lungs_extra),
    animation=_lungs_scene, credit=CREDIT, see_inside=("right_lung", "left_lung", "diaphragm"),
    inside_at_start=True, view=(0.0, 0.1, 0.92),
    structures=(
        Structure("trachea", "Trachea", (226, 196, 186), "Windpipe",
                  "A tube about 11 cm long held open by C-shaped rings of cartilage; it divides into the two main "
                  "bronchi."),
        Structure("bronchi", "Bronchial tree", (240, 206, 150), "Airways",
                  "The airways branch over and over, from the main bronchi to tiny bronchioles ending in about 300 "
                  "million air sacs (alveoli)."),
        Structure("arteries", "Pulmonary arteries", (70, 110, 230), "Oxygen-poor blood",
                  "Carry oxygen-poor blood from the heart's right ventricle to the lungs: the only arteries carrying "
                  "oxygen-poor blood."),
        Structure("veins", "Pulmonary veins", (220, 60, 60), "Oxygen-rich blood",
                  "Carry oxygen-rich blood back to the heart's left atrium: oxygen passes into the blood across the "
                  "alveoli's thin walls."),
        Structure("vessels_other", "Other small vessels", (170, 120, 200), "Blood vessels",
                  "Smaller vessels in the lungs, carrying blood to and from the air sacs."),
        Structure("diaphragm", "Diaphragm", (200, 90, 80), "Breathing muscle",
                  "A dome of muscle under the lungs: it contracts and flattens to breathe in, and relaxes to breathe "
                  "out."),
        Structure("right_lung", "Right lung (outline)", (240, 170, 180), "Three lobes",
                  "The right lung has three lobes. Its outline here is drawn round its airways and vessels, as the "
                  "source model has no lung surface."),
        Structure("left_lung", "Left lung (outline)", (240, 170, 180), "Two lobes",
                  "The left lung has two lobes and is a little smaller, leaving room for the heart (the cardiac "
                  "notch). Its outline is drawn round its airways and vessels."),
    ),
)

# -- the digestive system ----------------------------------------------------------------------------------------------

FOOD_S = 14.0


COLON = ((0.15, 0.25), (0.12, 0.55), (0.15, 0.88), (0.5, 0.8), (0.88, 0.9), (0.88, 0.55), (0.75, 0.2))
# ... the large intestine's way round (fractions of its box, the patient's right on the left): the caecum, up,
# across, down, the sigmoid colon
WHERE = {"esophagus": "the oesophagus", "stomach": "the stomach", "duodenum": "the duodenum",
         "small_intestine": "the small intestine", "large_intestine": "the large intestine", "rectum": "the rectum"}


def _food_path(c: dict, parts: dict):
    """The food's way: (points, the organ each stretch ends in)."""
    pts, organ = [], []

    def at(p, pid):
        pts.append(np.asarray(p, np.float64))
        organ.append(pid)

    if "esophagus" in parts:
        for p in centreline(parts["esophagus"][0], 8):
            at(p, "esophagus")
    for pid in ("stomach", "duodenum", "small_intestine"):
        if pid in c:
            at(c[pid], pid)
    if "large_intestine" in parts:
        v = np.asarray(parts["large_intestine"][0], np.float64)
        lo, hi = v.min(0), v.max(0)
        for fx, fy in COLON:
            target = np.array([lo[0] + fx * (hi[0] - lo[0]), lo[1] + fy * (hi[1] - lo[1]), (lo[2] + hi[2]) / 2])
            at(v[np.argmin(np.linalg.norm(v - target, axis=1))], "large_intestine")
    if "rectum" in parts:
        for p in centreline(parts["rectum"][0], 3):
            at(p, "rectum")
    return pts, organ


def _digestive_extra(parts):
    return {"food": atoms_mesh([(0, 0, 0)], [0.001])}


def _digestive_scene(t: float) -> Scene:
    cache = _CACHE.get("digestive")
    if cache is None:
        return Scene()
    if "path" not in cache:
        cache["path"] = _food_path(cache["centre"], cache["parts"])
    pts, organ = cache["path"]
    if len(pts) < 2:
        return Scene()
    point, k = _along(pts, (t / FOOD_S) % 1.0, segment=True)
    inside = organ[k + 1]
    glass = {inside, "liver"} if inside in ("stomach", "duodenum") else \
        {"small_intestine", "large_intestine"} if inside in ("small_intestine", "large_intestine") else {inside}
    # ... and what covers it: the liver over the stomach, the intestines over each other
    return Scene(geometry={"food": atoms_mesh([point], [0.03])}, emissive=frozenset({"food"}),
                 glass=frozenset(glass - {"esophagus"}),
                 caption=f"A mouthful of food passing through {WHERE[inside]}. The whole journey takes about 1 to 3 "
                         "days.")


DIGESTIVE = LabModel(
    id="digestive", name="Digestive System", subject="biology", blurb="From the oesophagus to the rectum, with the "
    "liver, gallbladder and pancreas", file="digestive.npz", make=_loader("digestive", _digestive_extra),
    animation=_digestive_scene, credit=CREDIT, view=(0.0, 0.05, 1.0),
    see_inside=("liver", "stomach", "large_intestine"),
    structures=(
        Structure("esophagus", "Oesophagus", (226, 150, 140), "Food pipe",
                  "A muscular tube about 25 cm long; waves of muscle (peristalsis) push food down to the stomach."),
        Structure("stomach", "Stomach", (232, 140, 120), "Churns and digests",
                  "Churns food with acid and pepsin, an enzyme that starts digesting proteins; food stays about 2 to "
                  "4 hours."),
        Structure("liver", "Liver", (160, 70, 60), "The largest gland",
                  "The largest internal organ: makes bile, stores glycogen and vitamins, and removes toxins from the "
                  "blood."),
        Structure("gallbladder", "Gallbladder", (110, 170, 90), "Stores bile",
                  "Stores bile from the liver and squeezes it into the duodenum to help digest fats."),
        Structure("pancreas", "Pancreas", (240, 200, 130), "Enzymes and insulin",
                  "Makes enzymes for digestion in the small intestine, and the hormones insulin and glucagon that "
                  "control blood sugar."),
        Structure("duodenum", "Duodenum", (236, 170, 130), "Small intestine, first part",
                  "The first 25 cm of the small intestine, where bile and pancreatic juice join the food."),
        Structure("small_intestine", "Small intestine", (240, 180, 160), "Absorbs nutrients",
                  "About 6 m long, lined with villi: most nutrients are absorbed into the blood here."),
        Structure("large_intestine", "Large intestine", (200, 150, 120), "Absorbs water",
                  "The caecum, the appendix and the colon: absorbs water and salts from what is left; its bacteria "
                  "make some vitamins."),
        Structure("rectum", "Rectum", (180, 120, 100), "The end",
                  "Holds the waste (faeces) until it leaves the body."),
        Structure("food", "Food", (240, 150, 40), "On its way",
                  "Chewed food (a bolus) moving along the digestive tract, broken down as it goes."),
    ),
)

# -- the urinary system ------------------------------------------------------------------------------------------------

URINE_S = 4.0


def _urine_paths(c: dict, parts: dict):
    paths = []
    for side in ("right", "left"):
        kid, ure = f"{side}_kidney", f"{side}_ureter"
        if kid in c and ure in parts and "bladder" in c:
            paths.append([c[kid]] + centreline(parts[ure][0], 18) + [c["bladder"]])
    return paths


def _urinary_extra(parts):
    return {"urine": atoms_mesh([(0, 0, 0)], [0.001])}


def _urinary_scene(t: float) -> Scene:
    cache = _CACHE.get("urinary")
    if cache is None:
        return Scene()
    if "paths" not in cache:
        cache["paths"] = _urine_paths(cache["centre"], cache["parts"])
    paths = cache["paths"]
    fill = (t / 12.0) % 1.0
    poses = {}
    if "bladder" in cache["parts"]:
        v = np.asarray(cache["parts"]["bladder"][0])
        bottom = v[np.argmin(v[:, 1])]
        poses["bladder"] = sh.about(sh.scale(1 + 0.15 * fill), bottom)
    geometry = {"urine": _dots(paths, t, URINE_S, 3, 0.014)} if paths else {}
    return Scene(poses=poses, geometry=geometry, emissive=frozenset({"urine"}),
                 caption="Urine flows from the kidneys down the ureters into the bladder, which slowly fills.")


URINARY = LabModel(
    id="urinary", name="Urinary System", subject="biology", blurb="The kidneys filter the blood; urine goes down the "
    "ureters to the bladder", file="urinary.npz", make=_loader("urinary", _urinary_extra), animation=_urinary_scene,
    credit=CREDIT, view=(0.0, 0.05, 1.0),
    structures=(
        Structure("right_kidney", "Right kidney", (170, 80, 80), "Filters the blood",
                  "Each kidney filters about 180 litres of blood plasma a day through about a million nephrons, "
                  "keeping water, salts and sugar and passing waste into the urine."),
        Structure("left_kidney", "Left kidney", (170, 80, 80), "Filters the blood",
                  "It also helps control blood pressure, and makes a hormone that tells the bone marrow to make red "
                  "blood cells."),
        Structure("right_ureter", "Right ureter", (230, 200, 120), "Carries urine",
                  "A muscular tube about 25-30 cm long; urine moves down it in small spurts."),
        Structure("left_ureter", "Left ureter", (230, 200, 120), "Carries urine",
                  "Waves of muscle push the urine down to the bladder, even when lying down."),
        Structure("bladder", "Urinary bladder", (230, 170, 130), "Stores urine",
                  "A stretchy muscular bag that stores urine: an adult's holds about 400-600 ml."),
        Structure("urine", "Urine", (250, 220, 70), "On its way",
                  "Water with urea, salts and other wastes filtered out of the blood."),
    ),
)

# -- the eye -----------------------------------------------------------------------------------------------------------

LIGHT_S = 2.4


def _eye_rays(parts: dict):
    """Parallel rays through the pupil: bent at the cornea, again at the lens, meeting on the back wall (the
    retina's place)."""
    allv = np.vstack([np.asarray(v, np.float64) for v, _, _ in parts.values()])
    lo, hi = allv.min(0), allv.max(0)
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    front, back = hi[2], lo[2]
    lens_z = float(np.asarray(parts["lens"][0])[:, 2].mean()) if "lens" in parts else front - 0.3 * (front - back)
    focus = np.array([cx, cy, back + 0.08 * (front - back)])
    rays = []
    for k in (-2, -1, 0, 1, 2):
        y = cy + k * 0.06 * (hi[1] - lo[1])
        rays.append([np.array([cx, y, front + 0.32]), np.array([cx, y, front]),
                     np.array([cx, cy + 0.8 * (y - cy), lens_z]), focus])
    return rays


def _eye_light(rays, t: float):
    tubes = [(a, b, 0.004) for ray in rays for a, b in zip(ray, ray[1:])]
    return sh.merge(bonds_mesh(tubes), _dots(rays, t, LIGHT_S, 3, 0.012))


def _eye_extra(parts):
    rays = _eye_rays(parts)
    _CACHE["eye_rays"] = rays
    return {"light": _eye_light(rays, 0.0)}


def _eye_scene(t: float) -> Scene:
    rays = _CACHE.get("eye_rays")
    if rays is None:
        return Scene()
    return Scene(geometry={"light": _eye_light(rays, t)}, emissive=frozenset({"light"}),
                 caption="Light is bent by the cornea and the lens and focused on the retina at the back, upside "
                         "down; the brain turns the picture the right way up.")


EYE = LabModel(
    id="eye", name="Human Eye", subject="biology", blurb="Its layers and lens, and how it focuses light",
    file="eye.npz", make=_loader("eye", _eye_extra), animation=_eye_scene, credit=CREDIT,
    see_inside=("sclera", "choroid", "cornea", "vitreous"), inside_at_start=True, view=(-1.25, 0.12, 0.78),
    structures=(
        Structure("cornea", "Cornea", (180, 220, 240), "Clear front window",
                  "The clear dome at the front: it does most of the bending (focusing) of the light."),
        Structure("iris", "Iris", (110, 150, 210), "Coloured ring",
                  "Its muscles widen or narrow the pupil, the hole in its middle, to let in more or less light."),
        Structure("lens", "Lens", (250, 230, 160), "Fine focusing",
                  "Clear and flexible: the ciliary muscles change its shape to focus on near or far things "
                  "(accommodation)."),
        Structure("suspensory", "Suspensory ligaments", (220, 200, 180), "Hold the lens",
                  "Fine fibres holding the lens in place and pulling on it to change its shape."),
        Structure("vitreous", "Vitreous body", (200, 230, 240), "Clear jelly",
                  "Clear jelly filling the eye behind the lens, keeping its round shape."),
        Structure("choroid", "Choroid", (170, 80, 90), "Blood supply",
                  "A layer full of blood vessels feeding the retina (the light-sensitive layer at the back, not "
                  "shown separately)."),
        Structure("sclera", "Sclera", (240, 236, 228), "The white of the eye",
                  "The tough white outer coat that protects the eye; the muscles that move the eye attach to it."),
        Structure("light", "Light rays", (255, 220, 80), "Focused",
                  "Parallel rays from something far away meet at one point on the retina: the eye is in focus."),
    ),
)

# -- the skeleton ------------------------------------------------------------------------------------------------------

SKELETON_PARTS = ("skull", "vertebral_column", "rib_cage", "clavicles", "scapulae", "humerus", "forearm", "hands",
                  "pelvis", "femur", "patellae", "leg", "feet", "other_bones")
SKELETON = LabModel(
    id="skeleton", name="Human Skeleton", subject="biology", blurb="206 bones: support, protection, movement",
    file="skeleton.npz", make=_loader("skeleton"), credit=CREDIT, view=(0.0, 0.05, 1.0),
    animation=lambda t: Scene(poses={p: sh.rotate((0, 1, 0), TAU * t / 20.0) for p in SKELETON_PARTS},
                              caption="An adult skeleton: 206 bones. It holds the body up, protects the organs, and "
                                      "its marrow makes blood cells."),
    structures=(
        Structure("skull", "Skull", (236, 226, 206), "Head",
                  "22 bones: the cranium protects the brain; the lower jaw (mandible) is the only one that moves."),
        Structure("vertebral_column", "Vertebral column", (230, 220, 196), "Backbone",
                  "33 vertebrae (some fused) around the spinal cord; its S-shaped curves absorb shocks."),
        Structure("rib_cage", "Ribs and sternum", (240, 232, 214), "Chest",
                  "12 pairs of ribs and the breastbone protect the heart and lungs, and move as we breathe."),
        Structure("clavicles", "Clavicles", (232, 222, 200), "Collarbones",
                  "Struts holding the shoulders out from the body; often broken in falls."),
        Structure("scapulae", "Scapulae", (226, 216, 194), "Shoulder blades",
                  "Flat triangular bones where many arm and back muscles attach."),
        Structure("humerus", "Humerus", (236, 226, 204), "Upper arm",
                  "The upper arm bone, from the shoulder to the elbow."),
        Structure("forearm", "Radius and ulna", (230, 220, 198), "Forearm",
                  "The two forearm bones; the radius turns round the ulna to rotate the hand."),
        Structure("hands", "Hands", (240, 230, 210), "27 bones each",
                  "Carpals, metacarpals and phalanges: many small bones for fine, precise movements."),
        Structure("pelvis", "Pelvis", (226, 214, 190), "Hips",
                  "The hip bones carry the upper body's weight to the legs and protect the bladder."),
        Structure("femur", "Femur", (236, 226, 204), "Thigh bone",
                  "The longest and strongest bone in the body."),
        Structure("patellae", "Patellae", (226, 214, 190), "Kneecaps",
                  "Inside the tendon of the thigh muscles, protecting the front of the knee."),
        Structure("leg", "Tibia and fibula", (232, 222, 200), "Lower leg",
                  "The shin bone (tibia) carries the weight; the thin fibula beside it steadies the ankle."),
        Structure("feet", "Feet", (240, 230, 210), "26 bones each",
                  "Arched to carry the body's weight and spring as we walk."),
        Structure("other_bones", "Other bones", (220, 210, 188), "Small bones",
                  "Smaller bones, such as the hyoid in the neck. An adult has 206 bones in all."),
    ),
)

# -- how each is built from BodyParts3D ---------------------------------------------------------------------------------

LIMB_BONES = (    # the limbs' trees also hold their muscles and vessels: only the bones, by name
    "re:^(left|right) (humerus|radius|ulna|femur|tibia|fibula|patella|scaphoid|lunate|triquetral|pisiform|trapezium|"
    "trapezoid|capitate|hamate|calcaneus|talus|cuboid bone|(medial|intermediate|lateral) cuneiform bone|"
    "(first|second|third|fourth|fifth) (metacarpal|metatarsal) bone)$",
    "re:^navicular bone of (left|right) foot$", "re:phalanx of (left|right) ")

BUILD = {   # model id: (the names it is made of, (part, names) the most specific first; ("*",) the rest[, options])
    "brain": (("brain",), (
        ("ventricles", ("left lateral ventricle", "right lateral ventricle", "third ventricle", "fourth ventricle",
                        "cerebral aqueduct")),
        ("diencephalon", ("hypothalamus", "epithalamus", "pineal body", "tuber cinereum",
                          "intermediate hypothalamic region", "re:thalam")),
        ("brainstem", ("midbrain", "pons", "medulla oblongata")),
        ("cerebellum", ("cerebellum",)),
        ("limbic_lobe", ("left limbic lobe", "right limbic lobe")),
        ("insula", ("left insula", "right insula")),
        ("frontal_lobe", ("left frontal lobe", "right frontal lobe")),
        ("parietal_lobe", ("left parietal lobe", "right parietal lobe")),
        ("temporal_lobe", ("left temporal lobe", "right temporal lobe")),
        ("occipital_lobe", ("left occipital lobe", "right occipital lobe")),
        ("deep", ("*",)))),
    # BodyParts3D's lungs are their airway and blood-vessel trees (no outer surface): the outlines are made on loading
    "lungs": (("right lung", "left lung", "trachea", "right main bronchus", "left main bronchus", "diaphragm",
               "pulmonary trunk", "right pulmonary artery", "left pulmonary artery", "re:pulmonary vein$"), (
        ("trachea", ("trachea",)),
        ("bronchi", ("tracheobronchial tree", "right bronchial tree", "left bronchial tree", "right main bronchus",
                     "left main bronchus", "re:segmental bronchial tree")),
        ("arteries", ("pulmonary trunk", "pulmonary arterial tree", "right pulmonary artery", "left pulmonary artery",
                      "re:lingular artery")),
        ("veins", ("re:pulmonary vein",)),
        ("diaphragm", ("diaphragm",)),
        ("vessels_other", ("*",)))),                    # none left over (2026-11-19), kept for other releases
    "digestive": (("esophagus", "stomach", "liver", "gallbladder", "pancreas", "small intestine", "large intestine"), (
        ("esophagus", ("esophagus",)), ("stomach", ("stomach",)), ("gallbladder", ("gallbladder",)),
        ("pancreas", ("pancreas",)), ("duodenum", ("duodenum",)), ("rectum", ("rectum",)),
        ("small_intestine", ("small intestine",)), ("large_intestine", ("large intestine",)),
        ("liver", ("*",)))),
    "urinary": (("right kidney", "left kidney", "right ureter", "left ureter", "urinary bladder"), (
        ("right_kidney", ("right kidney",)), ("left_kidney", ("left kidney",)), ("right_ureter", ("right ureter",)),
        ("left_ureter", ("left ureter",)), ("bladder", ("*",)))),
    "eye": (("right eyeball",), (
        ("cornea", ("right cornea",)), ("iris", ("right iris",)), ("lens", ("right lens",)),
        ("suspensory", ("suspensory ligament of right lens",)), ("vitreous", ("right vitreous body",)),
        ("choroid", ("right choroid",)), ("sclera", ("*",))), {"one_side": "iris"}),   # stray points far across
    "skeleton": (("skeletal system",) + LIMB_BONES, (     # "skeletal system": the trunk, skull and girdles only
        ("skull", ("skull", "mandible")),
        ("vertebral_column", ("vertebral column", "sacrum")),
        ("rib_cage", ("rib cage", "sternum")),
        ("clavicles", ("left clavicle", "right clavicle")), ("scapulae", ("left scapula", "right scapula")),
        ("humerus", ("left humerus", "right humerus")),
        ("forearm", ("left radius", "right radius", "left ulna", "right ulna")),
        ("hands", ("left hand", "right hand",
                   "re:^(left|right) (scaphoid|lunate|triquetral|pisiform|trapezium|trapezoid|capitate|hamate)$")),
        ("pelvis", ("left hip bone", "right hip bone", "bony pelvis")),
        ("femur", ("left femur", "right femur")), ("patellae", ("left patella", "right patella")),
        ("leg", ("left tibia", "right tibia", "left fibula", "right fibula")),
        ("feet", ("left foot", "right foot")),
        ("other_bones", ("*",)))),
}

MODELS = (HEART_LIVE, BRAIN, LUNGS, DIGESTIVE, URINARY, EYE, SKELETON)
