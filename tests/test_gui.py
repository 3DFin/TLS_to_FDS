import sys

import pytest

try:
    from PySide6.QtWidgets import QApplication

    from tls_to_fds.gui import TLS_to_FDS_GUI

    PYSIDE_AVAILABLE = True
except ImportError:
    PYSIDE_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not PYSIDE_AVAILABLE,
    reason="PySide6 / EGL shared libraries not available in this environment",
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


def test_gui_restart_controls_toggle(qapp):
    gui = TLS_to_FDS_GUI()
    # By default restart_active is False
    gui.ui.check_restart_active.setChecked(False)
    assert gui.ui.spin_dt_restart.isEnabled() is False
    assert gui.ui.lbl_dt_restart.isEnabled() is False

    # Toggle to True
    gui.ui.check_restart_active.setChecked(True)
    assert gui.ui.spin_dt_restart.isEnabled() is True
    assert gui.ui.lbl_dt_restart.isEnabled() is True


def test_gui_ember_thresholds_always_enabled(qapp):
    gui = TLS_to_FDS_GUI()
    gui.ui.check_track_embers.setChecked(False)
    assert gui.ui.spin_ember_density.isEnabled() is True
    assert gui.ui.spin_ember_velocity.isEnabled() is True

    gui.ui.check_track_embers.setChecked(True)
    assert gui.ui.spin_ember_density.isEnabled() is True
    assert gui.ui.spin_ember_velocity.isEnabled() is True


def test_gui_fire_arrival_time_checkbox(qapp):
    gui = TLS_to_FDS_GUI()
    assert hasattr(gui.ui, "check_out_fire_arrival")
    assert gui.ui.check_out_fire_arrival.isChecked() is False
    gui.ui.check_out_fire_arrival.setChecked(True)
    assert gui.ui.check_out_fire_arrival.isChecked() is True


def test_gui_wind_z_ref_spinbox(qapp):
    gui = TLS_to_FDS_GUI()
    assert hasattr(gui.ui, "spin_z_ref")
    assert gui.ui.spin_z_ref.value() == pytest.approx(10.0)
    gui.ui.spin_z_ref.setValue(2.5)
    assert gui.ui.spin_z_ref.value() == pytest.approx(2.5)


def test_gui_ground_fuel_labels_and_tooltips(qapp):
    gui = TLS_to_FDS_GUI()
    assert "Bulk Density" in gui.ui.lbl_layer_bd.text()
    assert "Density Bins" in gui.ui.lbl_num_litter_bins.text()
    assert "Bare Soil" in gui.ui.check_litter.toolTip()
    assert "SURF" in gui.ui.lbl_num_litter_bins.toolTip()


def test_gui_domain_tooltips_and_embedded_visualizer(qapp):
    from pathlib import Path

    gui = TLS_to_FDS_GUI()
    assert "Forest / Fire Core" in gui.ui.spin_lateral_pad.toolTip()
    assert "Sky_1" in gui.ui.spin_top_pad.toolTip()
    assert "MPI" in gui.ui.spin_mpi_x.toolTip()

    html = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "tls_to_fds"
        / "mesh_visualizer.html"
    ).read_text(encoding="utf-8")
    assert "params.get('embedded') === '1'" in html
    assert "Forest / Fire Core:" in html


def test_gui_litter_model_stacked_visibility(qapp):
    gui = TLS_to_FDS_GUI()
    gui.ui.check_litter.setChecked(True)

    # Uniform mode: neither Model 1 nor Model 2 box should be visible (isHidden is True)
    gui.ui.combo_litter_model.setCurrentText("Uniform (Default)")
    assert gui.ui.groupBox_7.isHidden() is True
    assert gui.ui.groupBox_8.isHidden() is True

    # Model 1 mode: Model 1 box visible (isHidden False), Model 2 box hidden
    gui.ui.combo_litter_model.setCurrentText("Model 1: Tree map and Distance Decay")
    assert gui.ui.groupBox_7.isHidden() is False
    assert gui.ui.groupBox_8.isHidden() is True

    # Model 2 mode: Model 2 box visible, Model 1 box hidden
    gui.ui.combo_litter_model.setCurrentText(
        "Model 2: Canopy Turnover and Fall Dispersion"
    )
    assert gui.ui.groupBox_7.isHidden() is True
    assert gui.ui.groupBox_8.isHidden() is False

    # If litter checkbox is disabled, both should hide
    gui.ui.check_litter.setChecked(False)
    assert gui.ui.groupBox_7.isHidden() is True
    assert gui.ui.groupBox_8.isHidden() is True


def test_gui_dtm_button_enabled_states(qapp):
    gui = TLS_to_FDS_GUI()
    gui.ui.check_litter.setChecked(True)

    # Uniform mode: DTM controls disabled
    gui.ui.combo_litter_model.setCurrentText("Uniform (Default)")
    assert gui.ui.btn_dtm_path.isEnabled() is False

    # Model 1 mode: DTM controls enabled
    gui.ui.combo_litter_model.setCurrentText("Model 1: Tree map and Distance Decay")
    assert gui.ui.btn_dtm_path.isEnabled() is True


def test_theme_switching(qapp):
    gui = TLS_to_FDS_GUI()
    gui.change_theme("Light")
    assert gui.current_theme == "Light"
    assert "background-color: #f8f9fa" in gui.ui.styleSheet()

    gui.change_theme("Forest Green")
    assert gui.current_theme == "Forest Green"
    assert "background-color: #0f1c18" in gui.ui.styleSheet()

    gui.change_theme("Fire & Smoke")
    assert gui.current_theme == "Fire & Smoke"
    assert "background-color: #26272b" in gui.ui.styleSheet()

    gui.change_theme("Dark")
    assert gui.current_theme == "Dark"
    assert "background-color: #1e1e24" in gui.ui.styleSheet()


def test_gui_fuel_layer_classes(qapp, tmp_path):
    from unittest.mock import patch

    gui = TLS_to_FDS_GUI()
    gui.ui.combo_preset.setCurrentText("ponderosa_pine_summer")

    # Create dummy point cloud file
    dummy_file = tmp_path / "canopy.las"
    dummy_file.write_text("dummy")

    with patch(
        "PySide6.QtWidgets.QFileDialog.getOpenFileNames",
        return_value=([str(dummy_file)], ""),
    ):
        gui.add_layer_row()

    assert gui.ui.table_fuel_layers.rowCount() >= 1
    last_row = gui.ui.table_fuel_layers.rowCount() - 1
    combo = gui.ui.table_fuel_layers.cellWidget(last_row, 1)
    assert combo is not None

    items = [combo.itemText(i) for i in range(combo.count())]
    assert items == ["Canopy layer", "Surface layer", "Trunks"]
    assert "Ground Fuel" not in items

    # Verify parameters update when changing classes
    combo.setCurrentText("Canopy layer")
    assert float(gui.ui.table_fuel_layers.item(last_row, 2).text()) == 0.4

    combo.setCurrentText("Surface layer")
    assert float(gui.ui.table_fuel_layers.item(last_row, 2).text()) == 0.8

    combo.setCurrentText("Trunks")
    assert float(gui.ui.table_fuel_layers.item(last_row, 2).text()) == 10.0
