from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import sys

from dotenv import load_dotenv

from gis_agent.core.context import ContextConfig
from gis_agent.core.memory import MemoryConfig
from gis_agent.core.model import DEEPSEEK_MAX_OUTPUT_TOKENS, ModelConfig


def configured_path(name: str, default: Path, project: Path) -> Path:
    value = Path(os.environ.get(name, str(default))).expanduser()
    return (value if value.is_absolute() else project / value).resolve()


def configured_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name, str(default)).lower()
    if value not in {"true", "false", "1", "0"}:
        raise ValueError(f"{name} 必须是 true、false、1 或 0。")
    return value in {"true", "1"}


def configured_fonts(project: Path) -> tuple[Path, ...]:
    value = os.environ.get("GIS_AGENT_FONT_FILES")
    if value is None:
        return ()
    paths = [Path(item.strip()).expanduser() for item in value.split(";") if item.strip()]
    return tuple((path if path.is_absolute() else project / path).resolve() for path in paths)


def infer_model_supports_images(model: str) -> bool:
    """Default vision on for all providers/models except known legacy text-only endpoints."""
    low = model.strip().lower()
    if low in {"deepseek-chat", "deepseek-reasoner", "deepseek-v3", "deepseek-r1"}:
        return False
    return True


def configured_model() -> ModelConfig:
    provider = os.environ.get("GIS_AGENT_PROVIDER", "deepseek")
    if provider not in {"deepseek", "openai", "compatible"}:
        raise ValueError("GIS_AGENT_PROVIDER 必须是 deepseek、openai 或 compatible。")
    deepseek = provider == "deepseek"
    model = os.environ.get("GIS_AGENT_MODEL", "deepseek-flash" if deepseek else "")
    window = os.environ.get("GIS_AGENT_CONTEXT_WINDOW", "1048576" if deepseek else "")
    if not model or not window:
        raise ValueError("请设置 GIS_AGENT_MODEL 和 GIS_AGENT_CONTEXT_WINDOW。")
    supports_images = configured_bool("GIS_AGENT_VISION", infer_model_supports_images(model))
    base_url = {
        "deepseek": "https://api.deepseek.com",
        "openai": "https://api.openai.com/v1",
        "compatible": "",
    }[provider]
    return ModelConfig(
        model=model,
        base_url=os.environ.get("GIS_AGENT_BASE_URL", base_url),
        max_tokens=int(
            os.environ.get(
                "GIS_AGENT_MAX_OUTPUT_TOKENS",
                str(DEEPSEEK_MAX_OUTPUT_TOKENS) if deepseek else "8192",
            )
        ),
        context_window=int(window),
        tokenizer=os.environ.get(
            "GIS_AGENT_TOKENIZER",
            "deepseek-ai/DeepSeek-V4.1-Flash-1017" if deepseek else "bytes",
        ),
        provider=provider,
        output_parameter=os.environ.get(
            "GIS_AGENT_OUTPUT_PARAMETER",
            "max_completion_tokens" if provider == "openai" else "max_tokens",
        ),
        supports_images=supports_images,
        image_tokens=int(os.environ.get("GIS_AGENT_IMAGE_TOKENS", "1024" if supports_images else "0")),
    )


@dataclass(frozen=True)
class QGISConfig:
    process_launcher: Path
    python_launcher: Path
    font_files: tuple[Path, ...] = ()
    auto_detected: bool = False

    def __post_init__(self) -> None:
        for path in (self.process_launcher, self.python_launcher):
            if not path.is_file():
                raise FileNotFoundError(f"QGIS 启动器不存在：{path}")


def _mac_qgis_launchers(root: Path) -> tuple[Path, Path] | None:
    for directory in (root / "Contents/MacOS", root / "Contents/MacOS/bin", root, root / "bin"):
        proc = directory / "qgis_process"
        if not proc.is_file() or not os.access(proc, os.X_OK):
            continue
        for python in (directory / "python3", *sorted(directory.glob("python3.*")), directory / "python"):
            if python.is_file() and os.access(python, os.X_OK):
                return proc, python
    return None


def _qgis_launchers_in_dir(root: Path) -> tuple[Path, Path] | None:
    if sys.platform == "darwin":
        return _mac_qgis_launchers(root)
    bin_dir = root / "bin"
    if not bin_dir.is_dir():
        return None
    if os.name == "nt":
        pairs = (
            ("qgis_process-qgis-ltr.bat", "python-qgis-ltr.bat"),
            ("qgis_process-qgis.bat", "python-qgis.bat"),
            ("qgis_process.bat", "python.exe"),
        )
    else:
        pairs = (("qgis_process", "python3"), ("qgis_process", "python"))
    for proc_name, py_name in pairs:
        proc_path = bin_dir / proc_name
        py_path = bin_dir / py_name
        if proc_path.is_file() and py_path.is_file():
            return proc_path, py_path
    return None


def _windows_drives() -> tuple[str, ...]:
    if os.name != "nt":
        return ()
    if hasattr(os, "listdrives"):
        return tuple(d.rstrip("\\/") for d in os.listdrives())
    return tuple(f"{c}:" for c in "CDEFGHIJKLMNOPQRSTUVWXYZ" if Path(f"{c}:/").exists())


def detect_qgis(project: Path | None = None, fonts: tuple[Path, ...] = ()) -> QGISConfig | None:
    """探测本机 QGIS 启动器；支持显式环境变量优先、PATH 查找与 GIS_AGENT_QGIS_DISABLE=1 关闭。"""
    if configured_bool("GIS_AGENT_QGIS_DISABLE", False):
        return None
    base = project or Path.cwd()
    if os.environ.get("GIS_AGENT_QGIS_DIR") or os.environ.get("GIS_AGENT_QGIS_PROCESS"):
        qgis_dir = configured_path("GIS_AGENT_QGIS_DIR", base, base)
        if sys.platform == "darwin":
            found = _qgis_launchers_in_dir(qgis_dir)
            if found is None and not (os.environ.get("GIS_AGENT_QGIS_PROCESS") and os.environ.get("GIS_AGENT_QGIS_PYTHON")):
                raise FileNotFoundError(f"未找到 QGIS 启动器：{qgis_dir}")
            return QGISConfig(
                configured_path("GIS_AGENT_QGIS_PROCESS", found[0] if found else qgis_dir / "Contents/MacOS/qgis_process", base),
                configured_path("GIS_AGENT_QGIS_PYTHON", found[1] if found else qgis_dir / "Contents/MacOS/python3", base),
                fonts,
            )
        return QGISConfig(
            configured_path("GIS_AGENT_QGIS_PROCESS", qgis_dir / "bin/qgis_process-qgis-ltr.bat", base),
            configured_path("GIS_AGENT_QGIS_PYTHON", qgis_dir / "bin/python-qgis-ltr.bat", base),
            fonts,
            auto_detected=False,
        )
    for cmd_name in (
        ("qgis_process-qgis-ltr.bat", "qgis_process-qgis.bat", "qgis_process.bat", "qgis_process")
        if os.name == "nt"
        else ("qgis_process",)
    ):
        which_proc = shutil.which(cmd_name)
        if which_proc:
            proc_dir = Path(which_proc).resolve().parent
            found = _qgis_launchers_in_dir(proc_dir if sys.platform == "darwin" else proc_dir.parent)
            if found is not None:
                return QGISConfig(found[0], found[1], fonts, auto_detected=True)
    if os.name == "nt":
        candidates: list[Path] = []
        for drive in _windows_drives():
            pf = Path(f"{drive}/Program Files")
            if pf.is_dir():
                candidates.extend(sorted(pf.glob("QGIS*"), reverse=True))
            candidates.extend([Path(f"{drive}/OSGeo4W64"), Path(f"{drive}/OSGeo4W"), Path(f"{drive}/exe/qgis")])
        for root in candidates:
            found = _qgis_launchers_in_dir(root)
            if found is not None:
                return QGISConfig(found[0], found[1], fonts, auto_detected=True)
    elif sys.platform == "darwin":
        for root in sorted(Path("/Applications").glob("QGIS*.app"), reverse=True):
            found = _qgis_launchers_in_dir(root)
            if found is not None:
                return QGISConfig(found[0], found[1], fonts, auto_detected=True)
    else:
        for root in (Path("/usr"), Path("/usr/local"), Path("/opt/qgis")):
            found = _qgis_launchers_in_dir(root)
            if found is not None:
                return QGISConfig(found[0], found[1], fonts, auto_detected=True)
    return None


@dataclass(frozen=True)
class ArcGISProConfig:
    propy_launcher: Path
    version: str | None = None

    def __post_init__(self) -> None:
        if not self.propy_launcher.is_file():
            raise FileNotFoundError(f"ArcGIS Pro 启动器不存在：{self.propy_launcher}")


def detect_arcgis_pro(project: Path | None = None) -> ArcGISProConfig | None:
    """探测本机 ArcGIS Pro propy.bat；可通过 GIS_AGENT_ARCGIS_PRO_DISABLE=1 关闭。"""
    if configured_bool("GIS_AGENT_ARCGIS_PRO_DISABLE", False):
        return None
    base = project or Path.cwd()
    if raw_propy := os.environ.get("GIS_AGENT_ARCGIS_PROPY", "").strip():
        p = Path(raw_propy).expanduser()
        cand = (p if p.is_absolute() else base / p).resolve()
        return ArcGISProConfig(cand, os.environ.get("GIS_AGENT_ARCGIS_PRO_VERSION") or None) if cand.is_file() else None
    if raw_dir := os.environ.get("GIS_AGENT_ARCGIS_PRO_DIR", "").strip():
        d = Path(raw_dir).expanduser()
        dir_path = (d if d.is_absolute() else base / d).resolve()
        cand = dir_path / "bin" / "Python" / "Scripts" / "propy.bat"
        return ArcGISProConfig(cand, os.environ.get("GIS_AGENT_ARCGIS_PRO_VERSION") or None) if cand.is_file() else None
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\ESRI\ArcGISPro") as key:
                install_dir, _ = winreg.QueryValueEx(key, "InstallDir")
                ver, _ = winreg.QueryValueEx(key, "Version")
                cand = Path(str(install_dir)) / "bin" / "Python" / "Scripts" / "propy.bat"
                if cand.is_file():
                    return ArcGISProConfig(cand, str(ver) if ver else None)
        except OSError:
            pass
        for drive in _windows_drives():
            for rel in (
                "Program Files/ArcGIS/Pro/bin/Python/Scripts/propy.bat",
                "ArcGIS/Pro/bin/Python/Scripts/propy.bat",
            ):
                cand = Path(f"{drive}/{rel}")
                if cand.is_file():
                    return ArcGISProConfig(cand, None)
    return None


@dataclass(frozen=True)
class AppConfig:
    project: Path
    session_root: Path
    output_root: Path
    qgis: QGISConfig | None
    model: ModelConfig
    context: ContextConfig
    memory: MemoryConfig | None
    api_key_env: str = "DEEPSEEK_API_KEY"
    max_retries: int = 3
    trust_env: bool = False
    python_executable: Path | None = None
    fonts: tuple[Path, ...] = ()
    arcgis_pro: ArcGISProConfig | None = None

    @property
    def python_launcher(self) -> Path:
        if self.python_executable is not None:
            return self.python_executable
        if self.qgis is not None and not self.qgis.auto_detected:
            return self.qgis.python_launcher
        # Resolving a venv symlink launches the base interpreter without its GIS packages.
        return Path(sys.executable).absolute()

    @property
    def font_files(self) -> tuple[Path, ...]:
        if self.fonts:
            return self.fonts
        if self.qgis is not None and self.qgis.font_files:
            return self.qgis.font_files
        return ()

    @classmethod
    def from_env(cls, project: Path) -> "AppConfig":
        project = project.expanduser().resolve()
        load_dotenv(project / ".env")
        fonts = configured_fonts(project)
        qgis = detect_qgis(project, fonts)
        explicit_python = (
            configured_path("GIS_AGENT_PYTHON", Path(sys.executable), project)
            if os.environ.get("GIS_AGENT_PYTHON")
            else None
        )
        model = configured_model()
        context = ContextConfig(
            request_token_limit=min(
                int(os.environ.get("GIS_AGENT_REQUEST_TOKENS", "900000")),
                model.context_window - (model.max_tokens or 0) - 16384,
            ),
            compact_ratio=float(os.environ.get("GIS_AGENT_COMPACT_RATIO", "0.45")),
        )
        memory = (
            MemoryConfig(
                project=project,
                auto_extract=configured_bool("GIS_AGENT_AUTO_EXTRACT", True),
                qgis_version=os.environ.get("GIS_AGENT_QGIS_VERSION", ""),
            )
            if configured_bool("GIS_AGENT_MEMORY", True)
            else None
        )
        return cls(
            project=project,
            session_root=configured_path("GIS_AGENT_SESSIONS_DIR", project / "sessions", project),
            output_root=configured_path("GIS_AGENT_OUTPUTS_DIR", project / "outputs", project),
            qgis=qgis,
            model=model,
            context=context,
            memory=memory,
            api_key_env=os.environ.get(
                "GIS_AGENT_API_KEY_ENV",
                {
                    "deepseek": "DEEPSEEK_API_KEY",
                    "openai": "OPENAI_API_KEY",
                    "compatible": "LLM_API_KEY",
                }[model.provider],
            ),
            max_retries=int(os.environ.get("GIS_AGENT_MAX_RETRIES", "3")),
            trust_env=configured_bool("GIS_AGENT_TRUST_ENV", False),
            python_executable=explicit_python,
            fonts=fonts,
            arcgis_pro=detect_arcgis_pro(project),
        )
