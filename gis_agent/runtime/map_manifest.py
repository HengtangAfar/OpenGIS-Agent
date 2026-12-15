import json
from pathlib import Path
import re
from typing import Any

from gis_agent.persistence.evidence import file_digest


MAP_DESCRIPTION = re.compile(r"地图|制图|出图|专题图|分布图|区位图|研究区图|\bmaps?\b|cartograph", re.I)
MAP_NAME = re.compile(r"(?:^|[_ -])map(?:$|[_ -])|study[_-]?area|地图|分布图|区位图", re.I)


def map_hygiene(figure: Path) -> dict[str, Any]:
    try:
        figure = figure.resolve()
        data = json.loads(figure.with_name("manifest.json").read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("ok") is not True:
            return {}
        diagnostics = data.get("layout_diagnostics")
        hygiene = diagnostics.get("hygiene") if isinstance(diagnostics, dict) else None
        required = ("text_overlap_warning", "subtitle_detected_warning", "callout_box_warning", "metadata_text_warning")
        if not isinstance(hygiene, dict) or not all(isinstance(hygiene.get(key), bool) for key in required):
            return {}
        files = data.get("files")
        outputs = data.get("outputs")
        if not isinstance(files, dict) or not isinstance(outputs, list):
            return {}
        declared = files.get(figure.suffix.lower()[1:])
        if not isinstance(declared, str) or Path(declared).resolve() != figure:
            return {}
        for entry in outputs:
            if isinstance(entry, dict) and isinstance(entry.get("path"), str) and Path(entry["path"]).resolve() == figure:
                return hygiene if figure.is_file() and entry.get("sha256") == file_digest(figure) else {}
    except (ValueError, OSError, RuntimeError):
        return {}
    return {}


def map_delivery_error(artifacts: list[str], description: str) -> dict[str, Any] | None:
    map_requested = MAP_DESCRIPTION.search(description)
    figures: set[Path] = set()
    for path in map(Path, artifacts):
        if path.is_dir():
            figures.update(item for item in path.glob("*.png") if item.name.lower() != "preview.png" and item.is_file())
        elif path.suffix.lower() in {".png", ".svg", ".pdf"}:
            figures.add(path)
    for figure in sorted(figures):
        if not (MAP_NAME.search(figure.stem) or (map_requested and figure.suffix.lower() != ".pdf")):
            continue
        if not map_hygiene(figure):
            return {"ok": False, "path": str(figure), "error": "缺少与当前地图匹配的有效 manifest.json 或体检结果，请用 export_figure() 重新导出并复核。"}
    return None
