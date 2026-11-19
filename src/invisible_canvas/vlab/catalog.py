"""What Virtual Lab offers (brain.md D104, D105): subjects, their models, each model's structures. Only models that
can be shown are offered (the user: "Do not create incomplete placeholder features and present them as working"): a
model made in code always, a model built from a download (the heart, the organs) once its file is there.

The fact cards are written here (short, school and college level), not by the AI; the AI's explanations come in a
later phase. A structure's `kind` is the line shown under its name ("Chamber", "Planet", ...).

D105 (the user: "more 3d models for differnt subjects of school and college with animations"; all four subjects
chosen): a model may be made in code (`make`) and animated (`animation(t) -> Scene`: each part's pose, the glowing
parts, a light at a point, a caption, a part's new shape); `see_inside` names the parts SEE INSIDE makes
see-through; `view` is its first view (yaw, pitch, zoom)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class Structure:
    id: str
    name: str
    colour: tuple                   # RGB
    kind: str                       # the line under its name: "Chamber", "Planet", ...
    fact: str


@dataclass
class Scene:
    """One moment of a model's animation."""
    poses: dict = field(default_factory=dict)          # part -> 4x4 (the model's space)
    emissive: frozenset = frozenset()                  # parts drawn glowing (unlit)
    light: tuple | None = None                         # a light at this point of the model (None: the usual two)
    caption: str = ""                                  # what is happening now (shown on the view)
    geometry: dict = field(default_factory=dict)       # part -> a new mesh (a net folding out)
    colours: dict = field(default_factory=dict)        # part -> RGB now (a lamp brightening, a spark)
    glass: frozenset = frozenset()                     # parts see-through now (the organ the food is in)


@dataclass(frozen=True)
class LabModel:
    id: str
    name: str
    subject: str
    blurb: str
    structures: tuple
    credit: str = ""
    file: str | None = None                            # built from a download, under models/vlab/
    make: Callable | None = None                       # made in code: () -> {part: mesh}
    animation: Callable | None = None                  # (t seconds) -> Scene
    see_inside: tuple = ()                             # the parts SEE INSIDE makes see-through
    view: tuple = (0.0, 0.0, 1.0)                      # the first view: yaw, pitch (radians), zoom
    still: Callable | None = None                      # the scene while there is no animation (the Sun glowing)
    inside_at_start: bool = False                      # SEE INSIDE on when it opens (the engine's cylinder)

    def path(self, root) -> Path | None:
        return None if self.file is None else Path(root) / "models" / "vlab" / self.file

    def installed(self, root) -> bool:
        """Made in code: always; made from a downloaded file (the heart, a molecule): once the file is there."""
        if self.file is not None:
            return self.path(root).is_file()
        return self.make is not None

    def parts(self, root) -> dict:
        """Its parts: made in code (from its file when it has one), or the built file itself."""
        if self.make is not None:
            return self.make(self.path(root)) if self.file is not None else self.make()
        from .renderer import load_parts
        return load_parts(self.path(root))

    def structure(self, sid: str | None) -> Structure | None:
        return next((s for s in self.structures if s.id == sid), None)

    def scene(self, t: float) -> Scene:
        if self.animation is not None:
            return self.animation(t)
        return self.still() if self.still is not None else Scene()


@dataclass(frozen=True)
class Subject:
    id: str
    name: str
    blurb: str


SUBJECTS = (Subject("biology", "Biology", "The human body, in 3D"),
            Subject("physics", "Physics and Earth", "Forces, motion, energy, the Earth and space"),
            Subject("chemistry", "Chemistry", "Molecules, crystals and the molecule of life"),
            Subject("maths", "Maths and engineering", "Shapes, their nets, and machines"))

HEART_CREDIT = ("Heart model: BodyParts3D, © The Database Center for Life Science, licensed under CC Attribution "
                "4.0 International (simplified for Virtual Lab)")

HEART = LabModel(
    id="heart", name="Human Heart", subject="biology", file="heart.npz",
    blurb="Its four chambers, four valves and the great vessels, from a real adult heart",
    credit=HEART_CREDIT,
    see_inside=("right_atrium", "right_ventricle", "left_atrium", "left_ventricle"),
    structures=(
        Structure("right_atrium", "Right atrium", (96, 120, 214), "Chamber",
                  "Receives oxygen-poor blood from the body through the superior and inferior venae cavae and passes "
                  "it to the right ventricle through the tricuspid valve. The heart's natural pacemaker, the "
                  "sinoatrial node, lies in its wall."),
        Structure("right_ventricle", "Right ventricle", (74, 100, 200), "Chamber",
                  "Pumps oxygen-poor blood through the pulmonary valve into the pulmonary trunk, to the lungs. Its "
                  "wall is thinner than the left ventricle's: the lungs need far less pressure than the body."),
        Structure("left_atrium", "Left atrium", (222, 104, 104), "Chamber",
                  "Receives oxygen-rich blood from the lungs through the pulmonary veins and passes it to the left "
                  "ventricle through the mitral valve."),
        Structure("left_ventricle", "Left ventricle", (200, 72, 76), "Chamber",
                  "The strongest chamber: its thick muscular wall pumps oxygen-rich blood through the aortic valve "
                  "into the aorta and on to the whole body."),
        Structure("aorta", "Aorta", (214, 56, 60), "Great vessel",
                  "The largest artery. It rises from the left ventricle, arches over the heart and carries "
                  "oxygen-rich blood to the whole body."),
        Structure("pulmonary_trunk", "Pulmonary trunk", (88, 118, 218), "Great vessel",
                  "Carries oxygen-poor blood from the right ventricle and divides into the right and left pulmonary "
                  "arteries, to the lungs: after birth, the only arteries with oxygen-poor blood."),
        Structure("superior_vena_cava", "Superior vena cava", (80, 106, 204), "Great vessel",
                  "Brings oxygen-poor blood from the head, neck, arms and upper chest into the right atrium."),
        Structure("inferior_vena_cava", "Inferior vena cava", (80, 106, 204), "Great vessel",
                  "The largest vein: brings oxygen-poor blood from the legs, abdomen and lower body into the right "
                  "atrium."),
        Structure("pulmonary_veins", "Pulmonary veins", (224, 96, 104), "Great vessel",
                  "Usually four veins that bring oxygen-rich blood from the lungs into the left atrium: after birth, "
                  "the only veins with oxygen-rich blood."),
        Structure("tricuspid_valve", "Tricuspid valve", (238, 224, 182), "Valve",
                  "Between the right atrium and the right ventricle. Its three leaflets, held by tendinous cords and "
                  "papillary muscles, close when the ventricle contracts so blood cannot flow back."),
        Structure("pulmonary_valve", "Pulmonary valve", (238, 224, 182), "Valve",
                  "Three half-moon cusps at the exit of the right ventricle: open while it contracts, shut when it "
                  "relaxes, so blood does not flow back from the pulmonary trunk."),
        Structure("mitral_valve", "Mitral valve", (238, 224, 182), "Valve",
                  "Between the left atrium and the left ventricle. Its two leaflets (it is also called the bicuspid "
                  "valve) close when the ventricle contracts so blood cannot flow back."),
        Structure("aortic_valve", "Aortic valve", (238, 224, 182), "Valve",
                  "Three half-moon cusps at the exit of the left ventricle into the aorta; the coronary arteries "
                  "begin just above them."),
        Structure("coronary_arteries", "Coronary arteries", (232, 70, 56), "The heart's own vessels",
                  "Branch from the aorta just above the aortic valve and supply the heart muscle itself with "
                  "oxygen-rich blood. A blocked coronary artery causes a heart attack."),
        Structure("cardiac_veins", "Cardiac veins", (84, 112, 228), "The heart's own vessels",
                  "Collect oxygen-poor blood from the heart muscle; most of it drains into the coronary sinus, which "
                  "empties into the right atrium."),
    ),
)


def all_models() -> list[LabModel]:
    """Every model, subject by subject (the made-in-code ones from their subject's module; a module's model with an id
    already listed takes its place: biology's beating heart replaces the still one)."""
    out = {HEART.id: HEART}
    for module in ("physics", "motion", "waves_light", "chemistry", "matter", "maths", "graphs", "biology", "cells"):
        try:
            mod = __import__(f"invisible_canvas.vlab.subjects.{module}", fromlist=["MODELS"])
        except ImportError:
            continue
        for m in getattr(mod, "MODELS", ()):
            out[m.id] = m
    return list(out.values())


MODELS = (HEART,)                                      # kept for the build (the heart's credit, its file)


def available(root) -> list[LabModel]:
    """The models that can be shown now (made in code, or built: `virtual-lab --build-heart`)."""
    return [m for m in all_models() if m.installed(root)]


def of_subject(models: list[LabModel], subject: str) -> list[LabModel]:
    return [m for m in models if m.subject == subject]
