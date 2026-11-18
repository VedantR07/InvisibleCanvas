"""What Virtual Lab offers (brain.md D104): subjects, their models, each model's structures. Only models whose file
is there are offered (the user: "Do not create incomplete placeholder features and present them as working").

The fact cards are written here (short, school level), not by the AI; the AI's explanations come in a later phase.
Colours follow the textbook convention: the right heart and the veins carrying oxygen-poor blood blue, the left heart
and the arteries carrying oxygen-rich blood red, the valves ivory."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Structure:
    id: str
    name: str
    colour: tuple                   # RGB
    kind: str                       # "chamber" | "vessel" | "valve" | "coronary"
    fact: str


@dataclass(frozen=True)
class LabModel:
    id: str
    name: str
    subject: str
    file: str                       # under models/vlab/
    blurb: str
    structures: tuple
    credit: str

    def path(self, root) -> Path:
        return Path(root) / "models" / "vlab" / self.file

    def structure(self, sid: str | None) -> Structure | None:
        return next((s for s in self.structures if s.id == sid), None)


@dataclass(frozen=True)
class Subject:
    id: str
    name: str
    blurb: str


SUBJECTS = (Subject("biology", "Biology", "The human body, in 3D"),)

HEART_CREDIT = ("Heart model: BodyParts3D, © The Database Center for Life Science, licensed under CC Attribution "
                "4.0 International (simplified for Virtual Lab)")

HEART = LabModel(
    id="heart", name="Human Heart", subject="biology", file="heart.npz",
    blurb="Its four chambers, four valves and the great vessels, from a real adult heart",
    credit=HEART_CREDIT,
    structures=(
        Structure("right_atrium", "Right atrium", (96, 120, 214), "chamber",
                  "Receives oxygen-poor blood from the body through the superior and inferior venae cavae and passes "
                  "it to the right ventricle through the tricuspid valve. The heart's natural pacemaker, the "
                  "sinoatrial node, lies in its wall."),
        Structure("right_ventricle", "Right ventricle", (74, 100, 200), "chamber",
                  "Pumps oxygen-poor blood through the pulmonary valve into the pulmonary trunk, to the lungs. Its "
                  "wall is thinner than the left ventricle's: the lungs need far less pressure than the body."),
        Structure("left_atrium", "Left atrium", (222, 104, 104), "chamber",
                  "Receives oxygen-rich blood from the lungs through the pulmonary veins and passes it to the left "
                  "ventricle through the mitral valve."),
        Structure("left_ventricle", "Left ventricle", (200, 72, 76), "chamber",
                  "The strongest chamber: its thick muscular wall pumps oxygen-rich blood through the aortic valve "
                  "into the aorta and on to the whole body."),
        Structure("aorta", "Aorta", (214, 56, 60), "vessel",
                  "The largest artery. It rises from the left ventricle, arches over the heart and carries "
                  "oxygen-rich blood to the whole body."),
        Structure("pulmonary_trunk", "Pulmonary trunk", (88, 118, 218), "vessel",
                  "Carries oxygen-poor blood from the right ventricle and divides into the right and left pulmonary "
                  "arteries, to the lungs: after birth, the only arteries with oxygen-poor blood."),
        Structure("superior_vena_cava", "Superior vena cava", (80, 106, 204), "vessel",
                  "Brings oxygen-poor blood from the head, neck, arms and upper chest into the right atrium."),
        Structure("inferior_vena_cava", "Inferior vena cava", (80, 106, 204), "vessel",
                  "The largest vein: brings oxygen-poor blood from the legs, abdomen and lower body into the right "
                  "atrium."),
        Structure("pulmonary_veins", "Pulmonary veins", (224, 96, 104), "vessel",
                  "Usually four veins that bring oxygen-rich blood from the lungs into the left atrium: after birth, "
                  "the only veins with oxygen-rich blood."),
        Structure("tricuspid_valve", "Tricuspid valve", (238, 224, 182), "valve",
                  "Between the right atrium and the right ventricle. Its three leaflets, held by tendinous cords and "
                  "papillary muscles, close when the ventricle contracts so blood cannot flow back."),
        Structure("pulmonary_valve", "Pulmonary valve", (238, 224, 182), "valve",
                  "Three half-moon cusps at the exit of the right ventricle: open while it contracts, shut when it "
                  "relaxes, so blood does not flow back from the pulmonary trunk."),
        Structure("mitral_valve", "Mitral valve", (238, 224, 182), "valve",
                  "Between the left atrium and the left ventricle. Its two leaflets (it is also called the bicuspid "
                  "valve) close when the ventricle contracts so blood cannot flow back."),
        Structure("aortic_valve", "Aortic valve", (238, 224, 182), "valve",
                  "Three half-moon cusps at the exit of the left ventricle into the aorta; the coronary arteries "
                  "begin just above them."),
        Structure("coronary_arteries", "Coronary arteries", (232, 70, 56), "coronary",
                  "Branch from the aorta just above the aortic valve and supply the heart muscle itself with "
                  "oxygen-rich blood. A blocked coronary artery causes a heart attack."),
        Structure("cardiac_veins", "Cardiac veins", (84, 112, 228), "coronary",
                  "Collect oxygen-poor blood from the heart muscle; most of it drains into the coronary sinus, which "
                  "empties into the right atrium."),
    ),
)

MODELS = (HEART,)


def available(root) -> list[LabModel]:
    """The models whose file is there (built: `virtual-lab --build-heart`)."""
    return [m for m in MODELS if m.path(root).is_file()]
