import re

import laspy
import numpy as np
import pytest

from tls_to_fds import fds_builder
from tls_to_fds.main import run_pipeline
from tls_to_fds.models import (
    DomainParams,
    EnvParams,
    GroundFuels,
    OutputParams,
    RuntimeConfig,
)


def test_ros_devc_lines_generation():
    bounds = [0.0, 0.0, 0.0, 10.0, 20.0, 5.0]

    # Test South Edge (Y-propagation)
    devc_y = fds_builder.generate_ros_devc_block(bounds, "Line: South Edge (y_min)")
    assert "RoS_Line_1" in devc_y
    assert "RoS_Line_4" in devc_y
    assert "MAXLOC Y" in devc_y
    # 20% of 10m = 2m offset (XB=2.00,2.00,0.00,20.00...)
    assert "XB=2.00,2.00,0.00,20.00" in devc_y

    # Test West Edge (X-propagation)
    devc_x = fds_builder.generate_ros_devc_block(bounds, "Line: West Edge (x_min)")
    assert "RoS_Line_1" in devc_x
    assert "RoS_Line_4" in devc_x
    assert "MAXLOC X" in devc_x
    # 20% of 20m = 4m offset (XB=0.00,10.00,4.00,4.00...)
    assert "XB=0.00,10.00,4.00,4.00" in devc_x


def test_dump_and_misc_block():
    out_params = OutputParams(
        hrrpua=True,
        flame=True,
        temp=True,
        wind=True,
        biomass=False,
        restart_active=True,
        dt_restart=50.0,
        dt_hrr=0.2,
        dt_devc=0.2,
        dt_part=0.2,
    )
    block = fds_builder.generate_dump_and_misc_block(out_params)
    assert "&DUMP DT_RESTART=50.00, DT_HRR=0.20, DT_DEVC=0.20, DT_PART=0.20 /" in block
    assert "&MISC RESTART=.FALSE. /" in block


def test_ember_material_adjustments():
    bp_no_embers = fds_builder.get_static_boilerplate(track_embers=False)
    assert "DENSITY               = 300.0" in bp_no_embers  # CHAR
    assert "DENSITY               = 67.0" in bp_no_embers  # ASH

    bp_embers = fds_builder.get_static_boilerplate(track_embers=True)
    assert "DENSITY               = 125.0" in bp_embers  # CHAR override Mell et al.
    assert "DENSITY               = 5.0" in bp_embers  # ASH override Mell et al.


def test_fuel_block_color_normalization():
    active_preset = {
        "Surface layer": {
            "color": "YELLOW GREEN",
            "moisture_fraction": 0.15,
            "sv_ratio": 8000.0,
            "length": 0.10,
            "drag": 1.2,
            "ember_particle": "T",
        }
    }
    layer_config = {
        "filename": "shrubs.las",
        "semantic_class": "Surface layer",
    }
    block = fds_builder.generate_fuel_block(
        layer_config, active_preset, env_params=None
    )
    assert "COLOR='GREEN YELLOW'" in block
    assert "COLOR='YELLOW GREEN'" not in block


def test_drag_coefficient_defaults():
    active_preset = {
        "Canopy layer": {
            "color": "FOREST GREEN",
            "moisture_fraction": 0.8,
            "sv_ratio": 3588.0,
            "length": 0.10,
            "drag": 1.2,
            "ember_particle": "T",
        }
    }
    # Layer without explicit drag inherits modern 1.2 default
    layer_config = {
        "filename": "canopy.las",
        "semantic_class": "Canopy layer",
    }
    block = fds_builder.generate_fuel_block(
        layer_config, active_preset, env_params=None
    )
    assert "DRAG_COEFFICIENT=1.2" in block

    # BFM dynamic ground surf defaults to 1.2 drag
    litter_surfs = [
        {
            "surf_id": "Litter_1",
            "bd_val": 15.0,
            "moisture": 0.1,
            "thickness": 0.05,
            "sv_ratio": 6000.0,
        }
    ]
    litter_vents = [{"xb": [0, 1, 0, 1, 0, 0], "surf_id": "Litter_1"}]
    ground_fuels = GroundFuels(
        litter_active=True,
        litter_depth=0.05,
        litter_bd=15.0,
        litter_moisture=0.1,
        litter_model_mode="Model 1: Tree Distance",
    )
    bfm_block = fds_builder.generate_bfm_surf(
        ground_fuels, active_preset, litter_surfs, litter_vents
    )
    assert "DRAG_COEFFICIENT          = 1.2" in bfm_block

    # Uniform BFM ground surf also emits 1.2 default drag
    uniform_fuels = GroundFuels(
        litter_active=True,
        litter_depth=0.05,
        litter_bd=15.0,
        litter_moisture=0.1,
        litter_model_mode="Uniform",
    )
    uniform_block = fds_builder.generate_bfm_surf(uniform_fuels, active_preset)
    assert "DRAG_COEFFICIENT = 1.2" in uniform_block


def test_particle_cell_centered_init():
    active_preset = {
        "Canopy layer": {
            "color": "FOREST GREEN",
            "moisture_fraction": 0.8,
            "sv_ratio": 3588.0,
            "length": 0.10,
            "drag": 1.2,
            "ember_particle": "T",
        }
    }
    # Default behavior: CELL_CENTERED is .TRUE.
    layer_config_default = {
        "filename": "canopy.las",
        "semantic_class": "Canopy layer",
    }
    block_default = fds_builder.generate_fuel_block(
        layer_config_default, active_preset, env_params=None
    )
    assert "CELL_CENTERED=.TRUE." in block_default
    assert "CELL_CENTERED=.FALSE." not in block_default

    # Explicit override: CELL_CENTERED can be set to False if desired
    layer_config_override = {
        "filename": "canopy.las",
        "semantic_class": "Canopy layer",
        "cell_centered": False,
    }
    block_override = fds_builder.generate_fuel_block(
        layer_config_override, active_preset, env_params=None
    )
    assert "CELL_CENTERED=.FALSE." in block_override


def test_multi_height_slice_planes():
    bounds = [0.0, 0.0, 0.0, 10.0, 10.0, 5.0]
    fuel_layers = []
    out_params = OutputParams(
        hrrpua=True,
        flame=True,
        temp=True,
        wind=True,
        biomass=False,
        slice_heights="0.5, 1.5, 2.5",
    )
    slcf_block = fds_builder.generate_output_blocks(out_params, bounds, fuel_layers)
    assert "&SLCF PBZ=0.50, QUANTITY='TEMPERATURE'" in slcf_block
    assert "&SLCF PBZ=1.50, QUANTITY='TEMPERATURE'" in slcf_block
    assert "&SLCF PBZ=2.50, QUANTITY='TEMPERATURE'" in slcf_block
    assert "&SLCF PBZ=0.50, QUANTITY='VELOCITY'" in slcf_block


def test_fire_arrival_time_bndf():
    bounds = [0.0, 0.0, 0.0, 10.0, 10.0, 5.0]
    out_off = OutputParams(
        hrrpua=False,
        flame=False,
        temp=False,
        wind=False,
        biomass=False,
        fire_arrival_time=False,
    )
    assert "FIRE ARRIVAL TIME" not in fds_builder.generate_output_blocks(
        out_off, bounds, []
    )

    out_on = OutputParams(
        hrrpua=False,
        flame=False,
        temp=False,
        wind=False,
        biomass=False,
        fire_arrival_time=True,
    )
    block = fds_builder.generate_output_blocks(out_on, bounds, [])
    assert "&BNDF QUANTITY='FIRE ARRIVAL TIME' /" in block


def test_wind_z_ref_in_assembled_fds(tmp_path):
    preset = {
        "Canopy layer": {
            "color": "FOREST GREEN",
            "moisture_fraction": 0.8,
            "sv_ratio": 3588.0,
            "length": 0.10,
            "drag": 1.2,
            "ember_particle": "T",
        }
    }
    env = EnvParams(
        sim_time=60.0,
        wind_dev_time=10.0,
        wind_dir=15.0,
        wind_speed=4.0,
        hrrpua=500.0,
        track_embers=False,
        ign_duration=10.0,
        obukhov=-350.0,
        z0=0.5,
        z_ref=2.0,
        ember_density=62.5,
        ember_velocity=0.0,
        ign_pattern="Line: South Edge (y_min)",
        vent_width=1.0,
    )
    fds_builder.assemble_fds_file(
        output_dir=tmp_path,
        sim_name="zref_test",
        base_bounds=[0.0, 0.0, 0.0, 10.0, 10.0, 10.0],
        sky_bounds=[0.0, 0.0, 10.0, 10.0, 10.0, 20.0],
        forest_bounds=[2.0, 2.0, 0.0, 8.0, 8.0, 6.0],
        nx=10,
        ny=10,
        nz=10,
        fuel_layers=[{"filename": "canopy.las", "semantic_class": "Canopy layer"}],
        active_preset=preset,
        env_params=env,
        ground_fuels=None,
        output_params=None,
        domain_params=DomainParams(
            lateral_pad=2.0, top_pad=10.0, sky_multiplier=2, mpi_x=1, mpi_y=1
        ),
        base_voxel=1.0,
    )
    fds_text = (tmp_path / "zref_test.fds").read_text()
    assert (
        "&WIND SPEED=4.00, DIRECTION=15.00, L=-350.00, Z_0=0.50, Z_REF=2.00 /"
        in fds_text
    )


def test_bare_soil_ground_when_litter_disabled(tmp_path):
    preset = {
        "Canopy layer": {
            "color": "FOREST GREEN",
            "moisture_fraction": 0.8,
            "sv_ratio": 3588.0,
            "length": 0.10,
            "drag": 1.2,
            "ember_particle": "T",
        }
    }
    ground_soil = GroundFuels(
        litter_active=False,
        litter_depth=0.05,
        litter_bd=15.0,
        litter_moisture=0.1,
        soil_ground=True,
    )
    fds_builder.assemble_fds_file(
        output_dir=tmp_path,
        sim_name="bare_soil_test",
        base_bounds=[0.0, 0.0, 0.0, 10.0, 10.0, 10.0],
        sky_bounds=[0.0, 0.0, 10.0, 10.0, 10.0, 20.0],
        forest_bounds=[2.0, 2.0, 0.0, 8.0, 8.0, 6.0],
        nx=10,
        ny=10,
        nz=10,
        fuel_layers=[{"filename": "canopy.las", "semantic_class": "Canopy layer"}],
        active_preset=preset,
        env_params=None,
        ground_fuels=ground_soil,
        output_params=None,
        domain_params=DomainParams(
            lateral_pad=2.0, top_pad=10.0, sky_multiplier=2, mpi_x=1, mpi_y=1
        ),
        base_voxel=1.0,
    )
    fds_text = (tmp_path / "bare_soil_test.fds").read_text()
    assert (
        "&SURF ID='Bare Soil', MATL_ID='SOIL', THICKNESS=0.2000, RGB=139,115,85 /"
        in fds_text
    )
    assert "SURF_ID='Bare Soil' /" in fds_text
    assert "Synthetic Ground Fuel" not in fds_text


def test_particle_diagnostics_and_voxel_comments():
    active_preset = {
        "Canopy layer": {
            "color": "FOREST GREEN",
            "moisture_fraction": 0.8,
            "sv_ratio": 3588.0,
            "length": 0.10,
            "drag": 1.2,
            "ember_particle": "T",
            "default_bulk_density": 0.4,
        }
    }
    bounds = [0.0, 0.0, 0.0, 10.0, 10.0, 5.0]
    fuel_layers = [
        {
            "filename": "canopy.las",
            "semantic_class": "Canopy layer",
            "voxel_count": 54120,
            "dynamic_bd_stats": {
                "min_bd": 0.08,
                "max_bd": 2.95,
                "p_fl_bar": 52.4,
                "mean_phi": 0.998,
                "min_phi": 0.994,
                "pct_under_90": 0.0,
            },
        },
        {
            "filename": "understory.las",
            "semantic_class": "Canopy layer",
            "voxel_count": 12880,
            "bulk_density": 1.5,
            "porosity_stats": {
                "mean_phi": 0.997,
                "pct_under_90": 0.0,
            },
        },
        {
            "filename": "dense_wood.las",
            "semantic_class": "Canopy layer",
            "voxel_count": 500,
            "bulk_density": 60.0,
            "porosity_stats": {
                "mean_phi": 0.88,
                "pct_under_90": 100.0,
            },
        },
    ]

    out_params = OutputParams(
        hrrpua=False,
        flame=False,
        temp=False,
        wind=False,
        biomass=True,
    )
    out_str = fds_builder.generate_output_blocks(out_params, bounds, fuel_layers)
    assert (
        "&DEVC ID='Total_Particles', QUANTITY='NUMBER OF PARTICLES', XYZ=0.00,5.00,0.00 /"
        in out_str
    )
    assert (
        "&DEVC ID='canopy_Particles', QUANTITY='NUMBER OF PARTICLES', PART_ID='canopy', XYZ=0.00,5.00,0.00 /"
        in out_str
    )
    assert (
        "&DEVC ID='understory_Particles', QUANTITY='NUMBER OF PARTICLES', PART_ID='understory', XYZ=0.00,5.00,0.00 /"
        in out_str
    )

    block_dyn = fds_builder.generate_fuel_block(
        fuel_layers[0], active_preset, env_params=None
    )
    assert "! Active Voxels: 54,120" in block_dyn
    assert (
        "! Dynamic Bulk Density Range: [0.08, 2.95] kg/m^3 (Mean micro-occupancy: 52.4)"
        in block_dyn
    )
    assert (
        "! Porosity (Void Fraction): Mean = 99.80%, Min = 99.40% (Solid rho = 500 kg/m^3)"
        in block_dyn
    )

    block_nom = fds_builder.generate_fuel_block(
        fuel_layers[1], active_preset, env_params=None
    )
    assert "! Active Voxels: 12,880" in block_nom
    assert "! Nominal Bulk Density: 1.50 kg/m^3" in block_nom
    assert "! Porosity (Void Fraction): 99.70% (Solid rho = 500 kg/m^3)" in block_nom

    block_dense = fds_builder.generate_fuel_block(
        fuel_layers[2], active_preset, env_params=None
    )
    assert "! Porosity (Void Fraction): 88.00% (Solid rho = 500 kg/m^3)" in block_dense
    assert "WARNING: Low porosity (phi < 0.90, beta > 10%)." in block_dense

    # Critical low porosity (< 0.50) triggers critical warning in .fds comments
    critical_layer = {
        "filename": "solid_log.las",
        "semantic_class": "Canopy layer",
        "voxel_count": 100,
        "bulk_density": 300.0,
        "porosity_stats": {
            "mean_phi": 0.40,
            "pct_under_90": 100.0,
            "pct_under_50": 100.0,
        },
    }
    block_crit = fds_builder.generate_fuel_block(
        critical_layer, active_preset, env_params=None
    )
    assert "WARNING: Critical low porosity (phi < 0.50, beta > 50%)." in block_crit


@pytest.fixture
def dummy_forest_setup(tmp_path):
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    output_dir = tmp_path / "output"
    output_dir.mkdir()

    # Create dummy point cloud (10m x 20m x 8m)
    las_path = input_dir / "trees.las"
    header = laspy.LasHeader(point_format=2, version="1.2")
    las = laspy.LasData(header)

    x_vals = np.linspace(10.0, 20.0, 10)
    y_vals = np.linspace(10.0, 30.0, 10)
    z_vals = np.linspace(0.0, 8.0, 10)

    las.x = x_vals
    las.y = y_vals
    las.z = z_vals
    las.write(las_path)

    dtm_path = tmp_path / "dtm.csv"
    dtm_path.write_text("x,y,z\n10.0,10.0,0.0\n20.0,30.0,0.0\n")

    return input_dir, output_dir, dtm_path


def test_spatial_placements_audit(dummy_forest_setup):
    input_dir, output_dir, dtm_path = dummy_forest_setup

    env_params = EnvParams(
        sim_time=120.0,
        wind_dev_time=15.0,
        wind_dir=0.0,
        wind_speed=3.0,
        hrrpua=500.0,
        track_embers=False,
        ign_duration=30.0,
        obukhov=-350.0,
        z0=0.5,
        ember_density=62.5,
        ember_velocity=0.0,
        ign_pattern="Line: South Edge (y_min)",
        vent_width=2.0,
        ros_tracking=True,
    )

    ground_fuels = GroundFuels(
        litter_active=True,
        litter_depth=0.05,
        litter_bd=15.0,
        litter_moisture=0.1,
        litter_model_mode="Model 2: Canopy Turnover",
        dtm_path=str(dtm_path),
        turnover_rate=0.20,
        accumulation_years=3.0,
        dispersion_sigma=1.5,
    )

    output_params = OutputParams(
        hrrpua=True,
        flame=True,
        temp=True,
        wind=True,
        biomass=True,
        slice_heights="0.5, 1.5, 3.0",
    )

    domain_params = DomainParams(
        lateral_pad=10.0, top_pad=20.0, sky_multiplier=2, mpi_x=2, mpi_y=2
    )

    config = RuntimeConfig(
        input_directory=str(input_dir),
        output_directory=str(output_dir),
        output_filename="audit_sim",
        preset_name="ponderosa_pine_summer",
        voxel_size=1.0,
        fuel_layers=[
            {
                "filename": "trees.las",
                "semantic_class": "Surface Fuel",
                "bulk_density": 1.5,
                "moisture_fraction": 0.1,
                "sv_ratio": 3588.0,
                "length": 0.10,
                "drag": 1.2,
            }
        ],
        env_params=env_params,
        ground_fuels=ground_fuels,
        output_params=output_params,
        domain_params=domain_params,
    )

    run_pipeline(config)

    fds_file = output_dir / "audit_sim.fds"
    assert fds_file.exists()
    fds = fds_file.read_text()

    # 1. Audit Open Mesh Boundary Vents
    assert "&VENT MB='XMIN', SURF_ID='OPEN' /" in fds
    assert "&VENT MB='XMAX', SURF_ID='OPEN' /" in fds
    assert "&VENT MB='YMIN', SURF_ID='OPEN' /" in fds
    assert "&VENT MB='YMAX', SURF_ID='OPEN' /" in fds
    assert "&VENT MB='ZMAX', SURF_ID='OPEN' /" in fds

    # 2. Audit Ignition Vent (South Edge: y_min=0.0 to 2.0, x=0.0 to 11.0)
    ign_match = re.search(
        r"&VENT XB=([\d\.\-]+),([\d\.\-]+),([\d\.\-]+),([\d\.\-]+),([\d\.\-]+),([\d\.\-]+), SURF_ID='IGN FIRE'",
        fds,
    )
    assert ign_match is not None
    x1, x2, y1, y2, z1, z2 = [float(val) for val in ign_match.groups()]
    assert (x1, x2) == (0.0, 11.0)
    assert (y1, y2) == (0.0, 2.0)
    assert (z1, z2) == (0.0, 0.0)

    # 3. Audit Litter VENT Placement (Bounded in forest domain [0..11] X and [0..21] Y)
    litter_vents = re.findall(
        r"&VENT XB=([\d\.\-]+),([\d\.\-]+),([\d\.\-]+),([\d\.\-]+),[\d\.\-]+,[\d\.\-]+, SURF_ID='Litter_Class_\d+'",
        fds,
    )
    assert len(litter_vents) > 0
    for lx1, lx2, ly1, ly2 in litter_vents:
        assert float(lx1) >= 0.0
        assert float(lx2) <= 11.0
        assert float(ly1) >= 0.0
        assert float(ly2) <= 21.0

    # 4. Audit SLCF Slice Heights (0.5, 1.5, 3.0 m)
    assert "&SLCF PBZ=0.50, QUANTITY='TEMPERATURE'" in fds
    assert "&SLCF PBZ=1.50, QUANTITY='TEMPERATURE'" in fds
    assert "&SLCF PBZ=3.00, QUANTITY='TEMPERATURE'" in fds
    assert "&SLCF PBZ=0.50, QUANTITY='HRRPUV'" in fds
    assert "&SLCF PBZ=1.50, QUANTITY='HRRPUV'" in fds
    assert "&SLCF PBZ=3.00, QUANTITY='HRRPUV'" in fds

    # 5. Audit Y-center Slice (Forest Y is 0..21, Y-center is 10.5)
    assert "&SLCF PBY=10.50, QUANTITY='TEMPERATURE'" in fds
    assert "&SLCF PBY=10.50, QUANTITY='HRRPUV'" in fds

    # 6. Audit RoS Trackers (4 lines parallel to Y, at 20%, 40%, 60%, 80% X offsets)
    assert "XB=2.20,2.20,0.00,21.00,0.00,9.00" in fds
    assert "XB=4.40,4.40,0.00,21.00,0.00,9.00" in fds
    assert "XB=6.60,6.60,0.00,21.00,0.00,9.00" in fds
    assert "XB=8.80,8.80,0.00,21.00,0.00,9.00" in fds

    # 7. Audit HEAD line termination and Unix EOL
    assert "&HEAD CHID='audit_sim', TITLE='TLS_to_FDS Generated Simulation' /" in fds
    raw_bytes = fds_file.read_bytes()
    assert b"\r\n" not in raw_bytes, (
        "FDS script must strictly use Unix '\\n' line endings."
    )

    # 8. Audit that every namelist in the file has a closing '/'
    # Strip comments
    lines = [
        line.strip()
        for line in fds.split("\n")
        if line.strip() and not line.strip().startswith("!")
    ]
    # In FDS, each namelist starts with & and must end with /
    in_namelist = False
    current_namelist = ""
    for line in lines:
        if line.startswith("&"):
            if in_namelist:
                pytest.fail(
                    f"Namelist '{current_namelist}' did not terminate with '/' before new namelist: '{line}'"
                )
            in_namelist = True
            current_namelist = line
        if in_namelist and line.endswith("/"):
            in_namelist = False
            current_namelist = ""

    assert not in_namelist, (
        f"Final namelist '{current_namelist}' did not terminate with '/'."
    )
