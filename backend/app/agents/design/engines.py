"""The two ways to judge a design: a model that looks at the screens, or fixed rules when there is none."""

import io
from typing import Protocol

from PIL import Image  # installed with fastembed

from app import llm
from app.agents.design import prompts, rules
from app.agents.design.schema import Conclusion, Item, Look, ScreenNote
from app.agents.design.snapshot import Screen
from app.knowledge import Passage

Usage = dict[str, int]
RULES_ENGINE = "rules"
_LONGEST_SIDE = 2000  # pixels. Larger pictures cost more and models shrink them anyway.


class Engine(Protocol):
    def look(
        self,
        screens: list[tuple[int, Screen]],
        images: dict[int, bytes],
        measured: list[Item],
        design_system: str,
    ) -> tuple[Look, Usage]: ...

    def conclude(
        self,
        title: str,
        screens: list[tuple[int, Screen]],
        notes: list[ScreenNote],
        items: list[Item],
        related: list[tuple[str, Passage]],
    ) -> tuple[Conclusion, Usage]: ...


class ModelEngine:
    def look(self, screens, images, measured, design_system):
        pictures = [
            llm.Picture(prompts.screen_label(number, screen), _shrink(images[number]))
            for number, screen in screens
            if number in images
        ]
        return llm.ask(Look, prompts.LOOK, prompts.look_input(screens, measured, design_system), pictures)

    def conclude(self, title, screens, notes, items, related):
        return llm.ask(
            Conclusion, prompts.CONCLUDE, prompts.conclude_input(title, screens, notes, items, related)
        )


class RulesEngine:
    def look(self, screens, images, measured, design_system):
        return rules.look(screens), {}

    def conclude(self, title, screens, notes, items, related):
        return rules.conclude(screens, notes, items), {}


def _shrink(data: bytes) -> bytes:
    image = Image.open(io.BytesIO(data))
    image.thumbnail((_LONGEST_SIDE, _LONGEST_SIDE))
    if image.mode in ("RGBA", "LA", "P"):  # see-through areas would turn black
        image = image.convert("RGBA")
        image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image)
    out = io.BytesIO()
    image.convert("RGB").save(out, "PNG")
    return out.getvalue()


def by_name(name: str) -> Engine:
    return RulesEngine() if name == RULES_ENGINE else ModelEngine()
