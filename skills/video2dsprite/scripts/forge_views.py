"""Drawn sprite views and the language used to describe them."""
from dataclasses import dataclass


@dataclass(frozen=True)
class View:
    camera: str
    facing: str
    toward: str
    away: str

    @property
    def words(self) -> str:
        return f"{self.camera} facing {self.facing}"


DRAWN_VIEWS = {
    "S": View("front view", "the viewer", "toward the viewer", "away from the viewer"),
    "SE": View("three-quarter front view", "down-right", "down-right", "up-left"),
    "E": View("side view", "RIGHT", "to the RIGHT", "to the LEFT"),
    "NE": View("three-quarter rear view", "up-right", "up-right", "down-left"),
    "N": View("back view", "away from the viewer", "away from the viewer", "toward the viewer"),
}
VIEW_ALIASES = {"side": "E", "front": "S", "back": "N"}
VIEW_CHOICES = (*DRAWN_VIEWS, *VIEW_ALIASES)
MIRRORED_VIEWS = ("SW", "W", "NW")


def view_label(value: str) -> str:
    """Normalize case while preserving the labels used by existing plans."""
    text = value.strip()
    return text.lower() if text.lower() in VIEW_ALIASES else text.upper()


def view_direction(value: str) -> str:
    label = view_label(value)
    return VIEW_ALIASES.get(label, label)


def reject_runtime_mirror(value: str) -> str:
    if view_label(value) in MIRRORED_VIEWS:
        raise ValueError(f"{value!r} is a runtime mirror. Drawn views are {', '.join(DRAWN_VIEWS)}")
    return value
