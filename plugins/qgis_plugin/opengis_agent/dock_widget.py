"""QGIS 桌面端停靠面板（仅在 Qt 主线程操作 QgsProject 与图层树，计算完全走 Ring 2 子进程）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .bridge_client import Ring2BridgeClient, build_qgis_workspace_context

_SPATIAL_VEC_EXTS = {".shp", ".gpkg", ".geojson", ".fgb", ".kml"}
_SPATIAL_RAS_EXTS = {".tif", ".tiff", ".img", ".vrt", ".asc"}


def collect_qgis_context(iface: Any) -> dict[str, Any]:
    """从 QGIS iface 安全采集当前选中图层、视野范围与工程路径。"""
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsProject

    project = QgsProject.instance()
    proj_file = project.fileName() or None
    proj_dir = str(Path(proj_file).parent) if proj_file else None
    canvas = iface.mapCanvas()
    extent_wgs84 = None
    active_crs = None
    try:
        crs = canvas.mapSettings().destinationCrs()
        if crs.isValid():
            active_crs = crs.authid() or crs.toWkt()
            tr = QgsCoordinateTransform(crs, QgsCoordinateReferenceSystem("EPSG:4326"), project)
            ext = tr.transformBoundingBox(canvas.extent())
            extent_wgs84 = (ext.xMinimum(), ext.yMinimum(), ext.xMaximum(), ext.yMaximum())
    except Exception:
        pass

    selected_sources = [lyr.source() for lyr in (iface.layerTreeView().selectedLayers() or []) if lyr.source()]
    visible_sources = [
        lyr.source()
        for lyr in project.mapLayers().values()
        if lyr.source()
    ]
    return build_qgis_workspace_context(
        selected_sources=selected_sources,
        visible_sources=visible_sources,
        extent_wgs84=extent_wgs84,
        active_crs=active_crs,
        project_path=proj_file or proj_dir,
    )


def add_result_layer_to_qgis(iface: Any, path_str: str) -> bool:
    """在 Qt 主线程将最终成果图层挂入 OpenGIS Results 分组。"""
    clean = path_str.split("|layername=", 1)[0]
    p = Path(clean)
    if not p.is_file():
        return False
    ext = p.suffix.lower()
    if ext in _SPATIAL_VEC_EXTS:
        layer = iface.addVectorLayer(path_str, p.stem, "ogr")
        return bool(layer and layer.isValid())
    if ext in _SPATIAL_RAS_EXTS:
        layer = iface.addRasterLayer(clean, p.stem)
        return bool(layer and layer.isValid())
    return False


class OpenGISPlugin:
    def __init__(self, iface: Any) -> None:
        self.iface = iface
        self.dock = None
        self.action = None
        self.bridge: Ring2BridgeClient | None = None

    def initGui(self) -> None:
        from qgis.PyQt.QtCore import Qt
        from qgis.PyQt.QtWidgets import QAction, QDockWidget, QLabel, QPushButton, QTextEdit, QVBoxLayout, QWidget

        self.action = QAction("OpenGIS Agent", self.iface.mainWindow())
        self.action.triggered.connect(self._toggle_dock)
        self.iface.addPluginToMenu("&OpenGIS Agent", self.action)

        dock = QDockWidget("OpenGIS Agent", self.iface.mainWindow())
        panel = QWidget(dock)
        layout = QVBoxLayout(panel)
        status = QLabel("就绪：连接 Ring 2 空间引擎后可发送分析/制图任务")
        prompt_box = QTextEdit()
        prompt_box.setPlaceholderText("输入空间分析或科研制图需求...")
        send_btn = QPushButton("发送至 OpenGIS")
        send_btn.clicked.connect(lambda: self._on_send(prompt_box, status))
        layout.addWidget(status)
        layout.addWidget(prompt_box)
        layout.addWidget(send_btn)
        dock.setWidget(panel)
        self.iface.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.dock = dock

    def _toggle_dock(self) -> None:
        if self.dock is not None:
            self.dock.setVisible(not self.dock.isVisible())

    def _on_send(self, prompt_box: Any, status_label: Any) -> None:
        text = prompt_box.toPlainText().strip()
        if not text:
            return
        repo_root = Path(__file__).resolve().parents[3]
        ctx = collect_qgis_context(self.iface)
        proj_dir = Path(ctx.get("project_path") or repo_root)
        if self.bridge is None:
            self.bridge = Ring2BridgeClient(repo_root, proj_dir)
        try:
            self.bridge.ensure_started()
            status_label.setText("已提交给 OpenGIS Ring 2 后台执行…")
            self.bridge.send_prompt("qgis_session", text, ctx)
            prompt_box.clear()
        except Exception as exc:
            status_label.setText(f"提交失败：{exc}")

    def unload(self) -> None:
        if self.action is not None:
            self.iface.removePluginMenu("&OpenGIS Agent", self.action)
        if self.dock is not None:
            self.iface.removeDockWidget(self.dock)
        if self.bridge is not None:
            self.bridge.shutdown()
