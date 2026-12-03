"""QGIS dock tool for inspecting energy-resolved and detector-channel rasters."""

from __future__ import annotations

import math
import re

from osgeo import gdal
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QAction,
    QComboBox,
    QDockWidget,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from qgis.core import (
    QgsCoordinateTransform,
    QgsProject,
    QgsRaster,
    QgsRasterLayer,
    QgsPointXY,
)
from qgis.gui import QgsMapToolEmitPoint

try:
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
except ImportError:
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg

from matplotlib.figure import Figure


_ENERGY_PATTERN = re.compile(r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)")
_CHANNEL_PATTERN = re.compile(
    r"(?:detector\s+)?channel\s*([-+]?(?:\d+\.?\d*|\.\d+))", re.I
)


def _source_path(layer: QgsRasterLayer) -> str:
    return layer.source().split("|", 1)[0]


def _spectrum_axis(layer: QgsRasterLayer) -> tuple[list[float], str]:
    dataset = gdal.Open(_source_path(layer), gdal.GA_ReadOnly)
    if dataset is None:
        raise ValueError(f"Could not open raster source: {_source_path(layer)}")

    axis_values = []
    axis_kind = None
    try:
        if dataset.RasterCount != layer.bandCount():
            raise ValueError("GDAL and QGIS report different raster band counts.")
        for index in range(1, dataset.RasterCount + 1):
            band = dataset.GetRasterBand(index)
            metadata = band.GetMetadata() or {}
            description = band.GetDescription() or ""
            value = metadata.get("incident_energy_eV")
            current_kind = "energy" if value is not None else None
            if value is None:
                value = metadata.get("detector_channel")
                if value is not None:
                    current_kind = "channel"
            if value is None:
                match = _ENERGY_PATTERN.search(description)
                if match and "ev" in description.lower():
                    value = match.group(1)
                    current_kind = "energy"
            if value is None:
                match = _CHANNEL_PATTERN.search(description)
                if match:
                    value = match.group(1)
                    current_kind = "channel"
            if value is None or current_kind is None:
                raise ValueError(
                    f"Band {index} has no incident-energy or detector-channel axis metadata."
                )
            if axis_kind is None:
                axis_kind = current_kind
            elif axis_kind != current_kind:
                raise ValueError("Raster bands mix incompatible spectrum axes.")
            axis_values.append(float(value))
    finally:
        dataset = None

    if any(not math.isfinite(value) for value in axis_values):
        raise ValueError("Spectrum axis metadata contains a non-finite value.")
    if any(right <= left for left, right in zip(axis_values, axis_values[1:])):
        raise ValueError("Spectrum axis values must be strictly increasing.")
    return axis_values, axis_kind


def _has_single_band_spectrum_metadata(layer: QgsRasterLayer) -> bool:
    dataset = gdal.Open(_source_path(layer), gdal.GA_ReadOnly)
    if dataset is None:
        return False
    try:
        band = dataset.GetRasterBand(1)
        if band is None:
            return False
        metadata = band.GetMetadata() or {}
        description = band.GetDescription() or ""
        return (
            "incident_energy_eV" in metadata
            or "detector_channel" in metadata
            or (
                "ev" in description.lower()
                and _ENERGY_PATTERN.search(description) is not None
            )
            or _CHANNEL_PATTERN.search(description) is not None
        )
    finally:
        dataset = None


class XanesSpectralInspector:
    def __init__(self, iface) -> None:
        self.iface = iface
        self.action = None
        self.dock = None
        self.layer_combo = None
        self.minimum_energy = None
        self.maximum_energy = None
        self.minimum_axis_label = None
        self.maximum_axis_label = None
        self.status_label = None
        self.canvas = None
        self.figure = None
        self.axes = None
        self.map_tool = None
        self.current_layer = None
        self.spectrum_axis = []
        self.axis_kind = None
        self.axis_label = None
        self.axis_unit = None
        self.axis_item_label = "bands"
        self.last_spectrum = None
        self.last_sample = None

    def initGui(self) -> None:
        self.action = QAction("XANES Spectral Inspector", self.iface.mainWindow())
        self.action.triggered.connect(self.show_dock)
        self.iface.addPluginToRasterMenu("XANES Spectral Inspector", self.action)
        self.iface.addToolBarIcon(self.action)

        self.dock = QDockWidget("XANES Spectral Inspector", self.iface.mainWindow())
        self.dock.setObjectName("XanesSpectralInspectorDock")
        body = QWidget(self.dock)
        layout = QVBoxLayout(body)

        self.layer_combo = QComboBox(body)
        layout.addWidget(self.layer_combo)

        controls = QFormLayout()
        self.minimum_energy = self._energy_spin(body)
        self.maximum_energy = self._energy_spin(body)
        self.minimum_axis_label = QLabel("Minimum energy (eV)", body)
        self.maximum_axis_label = QLabel("Maximum energy (eV)", body)
        controls.addRow(self.minimum_axis_label, self.minimum_energy)
        controls.addRow(self.maximum_axis_label, self.maximum_energy)
        layout.addLayout(controls)

        buttons = QHBoxLayout()
        self.sample_button = QPushButton("Click map to sample pixel", body)
        self.sample_button.clicked.connect(self.activate_pixel_tool)
        buttons.addWidget(self.sample_button)
        self.full_range_button = QPushButton("Full range", body)
        self.full_range_button.clicked.connect(self.set_full_energy_range)
        buttons.addWidget(self.full_range_button)
        layout.addLayout(buttons)

        self.figure = Figure(figsize=(7, 4), tight_layout=True)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.axes = self.figure.add_subplot(111)
        layout.addWidget(self.canvas)

        self.status_label = QLabel(
            "Select an energy- or channel-tagged spectrum raster, then click a pixel. "
            "Values are raw counts; no I0 or background correction is applied.",
            body,
        )
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        self.dock.setWidget(body)
        self.iface.addDockWidget(Qt.RightDockWidgetArea, self.dock)

        self.layer_combo.currentIndexChanged.connect(self._select_layer)
        self.minimum_energy.valueChanged.connect(self._redraw_spectrum)
        self.maximum_energy.valueChanged.connect(self._redraw_spectrum)
        self._refresh_layers()
        self.iface.layerTreeView().currentLayerChanged.connect(
            self._on_active_layer_changed
        )
        QgsProject.instance().layersAdded.connect(self._refresh_layers)
        QgsProject.instance().layersRemoved.connect(self._refresh_layers)

        self.map_tool = QgsMapToolEmitPoint(self.iface.mapCanvas())
        self.map_tool.canvasClicked.connect(self._sample_map_point)

    @staticmethod
    def _energy_spin(parent) -> QDoubleSpinBox:
        spin = QDoubleSpinBox(parent)
        spin.setDecimals(2)
        spin.setSingleStep(0.1)
        spin.setRange(0.0, 100000.0)
        return spin

    def unload(self) -> None:
        if self.map_tool and self.iface.mapCanvas().mapTool() is self.map_tool:
            self.iface.mapCanvas().unsetMapTool(self.map_tool)
        if self.iface.layerTreeView():
            try:
                self.iface.layerTreeView().currentLayerChanged.disconnect(
                    self._on_active_layer_changed
                )
            except TypeError:
                pass
        try:
            QgsProject.instance().layersAdded.disconnect(self._refresh_layers)
            QgsProject.instance().layersRemoved.disconnect(self._refresh_layers)
        except TypeError:
            pass
        if self.dock:
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
        if self.action:
            self.iface.removePluginRasterMenu(
                "XANES Spectral Inspector", self.action
            )
            self.iface.removeToolBarIcon(self.action)

    def show_dock(self) -> None:
        self.dock.show()
        self.dock.raise_()
        self._refresh_layers()

    def _refresh_layers(self, *_args) -> None:
        current_id = self.layer_combo.currentData() if self.layer_combo else None
        self.layer_combo.clear()
        for layer in QgsProject.instance().mapLayers().values():
            if isinstance(layer, QgsRasterLayer) and (
                layer.bandCount() > 1
                or (
                    layer.bandCount() == 1
                    and _has_single_band_spectrum_metadata(layer)
                )
            ):
                self.layer_combo.addItem(layer.name(), layer.id())

        selected = self.layer_combo.findData(current_id)
        if selected < 0:
            active = self.iface.activeLayer()
            if isinstance(active, QgsRasterLayer):
                selected = self.layer_combo.findData(active.id())
        self.layer_combo.setCurrentIndex(max(selected, 0))
        self._select_layer()

    def _on_active_layer_changed(self, layer) -> None:
        if isinstance(layer, QgsRasterLayer):
            index = self.layer_combo.findData(layer.id())
            if index >= 0:
                self.layer_combo.setCurrentIndex(index)

    def _select_layer(self, *_args) -> None:
        layer_id = self.layer_combo.currentData()
        layer = QgsProject.instance().mapLayer(layer_id) if layer_id else None
        if not isinstance(layer, QgsRasterLayer):
            self.current_layer = None
            self.spectrum_axis = []
            self.axis_kind = None
            self.last_spectrum = None
            self.axes.clear()
            self.canvas.draw_idle()
            return

        try:
            axis_values, axis_kind = _spectrum_axis(layer)
        except (OSError, ValueError) as error:
            self.current_layer = None
            self.spectrum_axis = []
            self.axis_kind = None
            QMessageBox.warning(self.dock, "XANES spectral inspector", str(error))
            return

        self.current_layer = layer
        self.spectrum_axis = axis_values
        self.axis_kind = axis_kind
        if axis_kind == "energy":
            self.axis_label = "Incident energy"
            self.axis_unit = "eV"
            minimum_label = "Minimum energy (eV)"
            maximum_label = "Maximum energy (eV)"
            band_label = "energy band"
            self.axis_item_label = "bands"
        else:
            self.axis_label = "Detector channel"
            self.axis_unit = "channel"
            minimum_label = "Minimum channel"
            maximum_label = "Maximum channel"
            band_label = "detector channel"
            self.axis_item_label = "channels"
        decimals, step = (2, 0.1) if axis_kind == "energy" else (0, 1)
        self.minimum_axis_label.setText(minimum_label)
        self.maximum_axis_label.setText(maximum_label)
        self.minimum_energy.blockSignals(True)
        self.maximum_energy.blockSignals(True)
        self.minimum_energy.setDecimals(decimals)
        self.maximum_energy.setDecimals(decimals)
        self.minimum_energy.setSingleStep(step)
        self.maximum_energy.setSingleStep(step)
        self.minimum_energy.setRange(axis_values[0], axis_values[-1])
        self.maximum_energy.setRange(axis_values[0], axis_values[-1])
        self.minimum_energy.setValue(axis_values[0])
        self.maximum_energy.setValue(axis_values[-1])
        self.minimum_energy.blockSignals(False)
        self.maximum_energy.blockSignals(False)
        self.last_spectrum = None
        self.axes.clear()
        self.canvas.draw_idle()
        self.status_label.setText(
            f"{layer.name()}: {len(axis_values)} {band_label}"
            f"{'s' if len(axis_values) != 1 else ''}, "
            f"{axis_values[0]:.2f}-{axis_values[-1]:.2f} {self.axis_unit}. "
            "Values are raw counts; no I0 or background correction is applied."
        )

    def activate_pixel_tool(self) -> None:
        if self.current_layer is None:
            self._refresh_layers()
        if self.current_layer is None:
            self.status_label.setText(
                "Load an energy-tagged or channel-tagged spectrum raster first."
            )
            return
        self.iface.mapCanvas().setMapTool(self.map_tool)
        self.status_label.setText("Click a valid raster pixel to plot its spectrum.")

    def set_full_energy_range(self) -> None:
        if not self.spectrum_axis:
            return
        self.minimum_energy.setValue(self.spectrum_axis[0])
        self.maximum_energy.setValue(self.spectrum_axis[-1])

    def _sample_map_point(self, canvas_point, _button=None) -> None:
        if self.current_layer is None:
            return
        try:
            transform = QgsCoordinateTransform(
                self.iface.mapCanvas().mapSettings().destinationCrs(),
                self.current_layer.crs(),
                QgsProject.instance(),
            )
            point = transform.transform(canvas_point)
            extent = self.current_layer.extent()
            x_resolution = self.current_layer.rasterUnitsPerPixelX()
            y_resolution = self.current_layer.rasterUnitsPerPixelY()
            column = math.floor((point.x() - extent.xMinimum()) / x_resolution)
            row = math.floor((extent.yMaximum() - point.y()) / y_resolution)
            if (
                column < 0
                or column >= self.current_layer.width()
                or row < 0
                or row >= self.current_layer.height()
            ):
                raise ValueError("The selected point is outside the raster.")

            pixel_center = QgsPointXY(
                extent.xMinimum() + (column + 0.5) * x_resolution,
                extent.yMaximum() - (row + 0.5) * y_resolution,
            )
            result = self.current_layer.dataProvider().identify(
                pixel_center, QgsRaster.IdentifyFormatValue
            )
            if not result.isValid():
                raise ValueError("QGIS could not read the selected pixel.")
            values_by_band = result.results()
            values = [
                values_by_band.get(index)
                for index in range(1, len(self.spectrum_axis) + 1)
            ]
            nodata = self.current_layer.dataProvider().sourceNoDataValue(1)
            cleaned = []
            for value in values:
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    number = math.nan
                if not math.isfinite(number) or (
                    self.current_layer.dataProvider().sourceHasNoDataValue(1)
                    and number == nodata
                ):
                    number = math.nan
                cleaned.append(number)

            if all(not math.isfinite(value) for value in cleaned):
                raise ValueError("The selected pixel is invalid at all spectrum bands.")
            x_center = extent.xMinimum() + (column + 0.5) * x_resolution
            y_center = extent.yMaximum() - (row + 0.5) * y_resolution
            self.last_spectrum = cleaned
            self.last_sample = (row, column, x_center, y_center)
            self._redraw_spectrum()
            location = (
                f"Pixel row {row}, column {column}; "
                f"sample-local x={x_center:.6g}, y={y_center:.6g} mm."
            )
            if len(self.spectrum_axis) == 1 and math.isfinite(cleaned[0]):
                axis_description = (
                    f"Incident energy {self.spectrum_axis[0]:.2f} eV"
                    if self.axis_kind == "energy"
                    else f"Detector channel {self.spectrum_axis[0]:g}"
                )
                location = (
                    f"{axis_description}; pixel value {cleaned[0]:.6g} counts. "
                    f"{location}"
                )
            self.status_label.setText(location)
        except (ArithmeticError, ValueError, RuntimeError) as error:
            self.status_label.setText(str(error))

    def _redraw_spectrum(self, *_args) -> None:
        if self.axes is None or self.canvas is None:
            return
        self.axes.clear()
        if self.last_spectrum is None:
            self.canvas.draw_idle()
            return

        lower = self.minimum_energy.value()
        upper = self.maximum_energy.value()
        if lower > upper:
            lower, upper = upper, lower
        axis_values = self.spectrum_axis
        selected = [
            lower <= axis_value <= upper and math.isfinite(count)
            for axis_value, count in zip(axis_values, self.last_spectrum)
        ]
        all_values = [
            value if math.isfinite(value) else math.nan
            for value in self.last_spectrum
        ]
        selected_axis_values = [
            axis_value for axis_value, keep in zip(axis_values, selected) if keep
        ]
        selected_values = [
            value for value, keep in zip(all_values, selected) if keep
        ]
        self.axes.plot(axis_values, all_values, color="#555555", linewidth=1.2)
        self.axes.scatter(
            selected_axis_values,
            selected_values,
            color="#d62728",
            s=16,
            zorder=3,
            label=(
                f"Selected range ({len(selected_axis_values)} "
                f"{self.axis_item_label})"
            ),
        )
        self.axes.axvspan(lower, upper, color="#d62728", alpha=0.12)
        self.axes.set_xlabel(f"{self.axis_label} ({self.axis_unit})")
        self.axes.set_ylabel(
            "Counts per detector channel"
            if self.axis_kind == "channel"
            else "Integrated counts"
        )
        self.axes.set_title("Raw pixel spectrum")
        self.axes.grid(True, alpha=0.25)
        self.axes.legend(loc="best")
        self.canvas.draw_idle()
