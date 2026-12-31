"""Character catalog managing starter characters and custom imported sprite sheets."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from PIL import Image

from pixels.core.constants import (
    ANIMATION_STATES,
    CHARACTERS_DIR,
    SPRITE_FRAMES_PER_ROW,
    SPRITE_FRAME_SIZE,
    USER_CHARACTERS_DIR,
)
from pixels.graphics.pixel_art_gen import generate_all_assets
from pixels.graphics.sprite_engine import SpriteSheet


@dataclass
class CharacterInfo:
    id: str
    name: str
    description: str
    image_path: Path
    frame_width: int = SPRITE_FRAME_SIZE
    frame_height: int = SPRITE_FRAME_SIZE
    frames_per_row: int = SPRITE_FRAMES_PER_ROW
    states: List[str] = field(default_factory=lambda: list(ANIMATION_STATES))
    fps: Dict[str, float] = field(default_factory=dict)
    accent: str = "#8B5CF6"
    builtin: bool = False


class CharacterLibrary:
    """Discovers built-in and user-imported sprite sheets and builds SpriteSheet objects."""

    def __init__(
        self,
        builtin_dir: Optional[Path] = None,
        user_dir: Optional[Path] = None,
    ) -> None:
        self.builtin_dir = builtin_dir or CHARACTERS_DIR
        self.user_dir = user_dir or USER_CHARACTERS_DIR
        self.user_dir.mkdir(parents=True, exist_ok=True)
        self._characters: Dict[str, CharacterInfo] = {}
        self.ensure_builtin_assets()
        self.reload()

    def ensure_builtin_assets(self) -> None:
        """Auto-generate starter sprite sheets if missing (first run safety)."""
        if not self.builtin_dir.exists() or not (self.builtin_dir / "tiny_robot.png").exists():
            generate_all_assets(self.builtin_dir)

    def reload(self) -> List[CharacterInfo]:
        self._characters.clear()
        for folder, is_builtin in ((self.builtin_dir, True), (self.user_dir, False)):
            if not folder.exists():
                continue
            for meta_file in sorted(folder.glob("*.json")):
                try:
                    data = json.loads(meta_file.read_text(encoding="utf-8"))
                    cid = str(data.get("id") or meta_file.stem)
                    img_path = folder / f"{cid}.png"
                    if not img_path.exists():
                        alt = meta_file.with_suffix(".png")
                        if not alt.exists():
                            continue
                        img_path = alt
                    info = CharacterInfo(
                        id=cid,
                        name=str(data.get("name") or cid.replace("_", " ").title()),
                        description=str(data.get("description") or "Custom character sprite sheet"),
                        image_path=img_path,
                        frame_width=int(data.get("frame_width", SPRITE_FRAME_SIZE)),
                        frame_height=int(data.get("frame_height", SPRITE_FRAME_SIZE)),
                        frames_per_row=int(data.get("frames_per_row", SPRITE_FRAMES_PER_ROW)),
                        states=list(data.get("states") or ANIMATION_STATES),
                        fps={k: float(v) for k, v in (data.get("fps") or {}).items()},
                        accent=str(data.get("accent") or "#8B5CF6"),
                        builtin=is_builtin,
                    )
                    self._characters[cid] = info
                except Exception:
                    continue
        return self.list_all()

    def list_all(self) -> List[CharacterInfo]:
        builtins = [c for c in self._characters.values() if c.builtin]
        customs = [c for c in self._characters.values() if not c.builtin]
        return builtins + customs

    def get(self, character_id: str) -> CharacterInfo:
        if character_id in self._characters:
            return self._characters[character_id]
        if "tiny_robot" in self._characters:
            return self._characters["tiny_robot"]
        if self._characters:
            return next(iter(self._characters.values()))
        raise FileNotFoundError("No character sprite sheets available.")

    def load_sheet(self, character_id: str, color_tint: str = "", tint_strength: float = 0.42) -> SpriteSheet:
        info = self.get(character_id)
        return SpriteSheet(
            image_path=info.image_path,
            frame_width=info.frame_width,
            frame_height=info.frame_height,
            states=info.states,
            frames_per_row=info.frames_per_row,
            fps_map=info.fps,
            color_tint=color_tint,
            tint_strength=tint_strength,
        )

    def import_sprite_sheet(
        self,
        source_png: Path | str,
        name: str,
        frame_width: int = 32,
        frame_height: int = 32,
        frames_per_row: int = 6,
        description: str = "Custom imported sprite sheet",
        accent: str = "#A78BFA",
        fps: float = 6.0,
    ) -> CharacterInfo:
        """Validate and import a custom PNG sprite sheet into user characters."""
        src = Path(source_png)
        if not src.exists():
            raise FileNotFoundError(f"Sprite sheet not found: {src}")
        with Image.open(src) as img:
            if img.width < frame_width or img.height < frame_height:
                raise ValueError(
                    f"Image ({img.width}x{img.height}) is smaller than a single frame ({frame_width}x{frame_height})."
                )
            cols = max(1, min(frames_per_row, img.width // frame_width))
            clean_name = name.strip() or src.stem
            slug = "".join(c.lower() if c.isalnum() else "_" for c in clean_name).strip("_") or "custom_char"
            cid = f"custom_{slug}"
            # Avoid overwriting different custom character silently
            counter = 1
            while cid in self._characters and self._characters[cid].builtin:
                cid = f"custom_{slug}_{counter}"
                counter += 1

            dest_png = self.user_dir / f"{cid}.png"
            img.convert("RGBA").save(dest_png, "PNG")

        meta = {
            "id": cid,
            "name": clean_name,
            "description": description,
            "frame_width": int(frame_width),
            "frame_height": int(frame_height),
            "frames_per_row": int(cols),
            "states": list(ANIMATION_STATES),
            "fps": {st: float(fps) for st in ANIMATION_STATES},
            "accent": accent,
            "builtin": False,
        }
        dest_json = self.user_dir / f"{cid}.json"
        dest_json.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        self.reload()
        return self.get(cid)

    def delete_custom(self, character_id: str) -> bool:
        info = self._characters.get(character_id)
        if info is None or info.builtin:
            return False
        for ext in (".png", ".json"):
            p = self.user_dir / f"{character_id}{ext}"
            if p.exists():
                p.unlink()
        self.reload()
        return True

    def duplicate_as_custom(self, character_id: str, new_name: str) -> CharacterInfo:
        info = self.get(character_id)
        return self.import_sprite_sheet(
            source_png=info.image_path,
            name=new_name,
            frame_width=info.frame_width,
            frame_height=info.frame_height,
            frames_per_row=info.frames_per_row,
            description=f"Customized from {info.name}",
            accent=info.accent,
        )
