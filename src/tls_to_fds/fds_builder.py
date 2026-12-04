"""FDS Input Script (.fds) Code Generator.

Assembles complete Fire Dynamics Simulator input scripts, including HEAD/TIME namelists,
multi-mesh parallel MPI grids, atmospheric boundary layer wind vents, ignition burners,
species/combustion reactions, solid materials, porous voxel obstacles, 1D BFM ground litter tiles,
diagnostic slice planes, and device output arrays.
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

import numpy as np

from .io_utils import (
    get_default,
    get_preset_class_props,
    normalize_fds_color,
    safe_get,
)


def generate_mesh_block(
    base_bounds: list[float],
    sky_bounds: list[float],
    nx: int,
    ny: int,
    nz: int,
    domain_params: Any,
    base_voxel: float,
) -> str:
    """Generates FDS &MESH and &MULT namelists for MPI domain partitioning.

    Parameters
    ----------
    base_bounds : list of float
        [xmin, ymin, zmin, xmax, ymax, zmax] coordinates for the base domain.
    sky_bounds : list of float
        [xmin, ymin, zmin, xmax, ymax, zmax] coordinates for the sky mesh.
    nx, ny, nz : int
        Grid cell counts along X, Y, Z for the base domain.
    domain_params : Any
        Domain parameters (mpi_x, mpi_y, sky_multiplier, top_pad).
    base_voxel : float
        Base voxel resolution in meters.

    Returns
    -------
    str
        Formatted FDS &MESH namelists.

    Raises
    ------
    ValueError
        If bounds or cell counts are invalid.
    """
    if len(base_bounds) != 6:
        raise ValueError(f"Expected 6 boundary coordinates, got {len(base_bounds)}")
    if nx <= 0 or ny <= 0 or nz <= 0:
        raise ValueError("Mesh cell counts must be strictly positive integers.")

    mpi_x = safe_get(domain_params, "mpi_x", get_default("domain_params", "mpi_x", 2))
    mpi_y = safe_get(domain_params, "mpi_y", get_default("domain_params", "mpi_y", 3))
    sky_mult = safe_get(
        domain_params,
        "sky_multiplier",
        get_default("domain_params", "sky_multiplier", 2),
    )
    top_pad = safe_get(
        domain_params, "top_pad", get_default("domain_params", "top_pad", 20.0)
    )

    x_min, y_min, z_min, x_max, y_max, z_max = base_bounds
    nx_per_mesh = nx // mpi_x
    ny_per_mesh = ny // mpi_y

    dx = (x_max - x_min) / mpi_x
    dy = (y_max - y_min) / mpi_y

    block = "!! FDS DOMAIN CONFIGURATION\n"
    mesh_idx = 1

    for i in range(mpi_x):
        for j in range(mpi_y):
            xb_min = x_min + (i * dx)
            xb_max = x_min + ((i + 1) * dx)
            yb_min = y_min + (j * dy)
            yb_max = y_min + ((j + 1) * dy)
            block += f"&MESH ID='Base_{mesh_idx}', IJK={nx_per_mesh},{ny_per_mesh},{nz}, XB={xb_min:.2f},{xb_max:.2f},{yb_min:.2f},{yb_max:.2f},{z_min:.2f},{z_max:.2f} /\n"
            mesh_idx += 1

    if top_pad > 0:
        sx_min, sy_min, sz_min, sx_max, sy_max, sz_max = sky_bounds
        sky_voxel = base_voxel * sky_mult
        snx = round((sx_max - sx_min) / sky_voxel)
        sny = round((sy_max - sy_min) / sky_voxel)
        snz = round((sz_max - sz_min) / sky_voxel)
        block += f"&MESH ID='Sky_1', IJK={snx},{sny},{snz}, XB={sx_min:.2f},{sx_max:.2f},{sy_min:.2f},{sy_max:.2f},{sz_min:.2f},{sz_max:.2f} /\n"

    block += "\n"

    for vent in ["XMIN", "XMAX", "YMIN", "YMAX", "ZMAX"]:
        block += f"&VENT MB='{vent}', SURF_ID='OPEN' /\n"

    return block + "\n"


def _format_porosity_comments(
    porosity_stats: dict[str, Any] | None, is_dynamic: bool
) -> str:
    """Formats void-fraction summary and threshold warnings for `.fds` layer comments."""
    if not porosity_stats or porosity_stats.get("mean_phi") is None:
        return ""

    if is_dynamic:
        mean_phi_pct = porosity_stats["mean_phi"] * 100.0
        min_phi_pct = porosity_stats["min_phi"] * 100.0
        text = f"! Porosity (Void Fraction): Mean = {mean_phi_pct:.2f}%, Min = {min_phi_pct:.2f}% (Solid rho = 500 kg/m^3)\n"
        if porosity_stats.get("pct_under_50", 0.0) > 0:
            text += (
                f"! WARNING: Critical low porosity (phi < 0.50, beta > 50%) in "
                f"{porosity_stats['pct_under_50']:.1f}% of voxels.\n"
            )
        elif porosity_stats.get("pct_under_90", 0.0) > 0:
            text += f"! WARNING: Low porosity (phi < 0.90) in {porosity_stats['pct_under_90']:.1f}% of voxels.\n"
        return text

    phi_pct = porosity_stats["mean_phi"] * 100.0
    text = f"! Porosity (Void Fraction): {phi_pct:.2f}% (Solid rho = 500 kg/m^3)\n"
    if porosity_stats.get("pct_under_50", 0.0) > 0:
        text += "! WARNING: Critical low porosity (phi < 0.50, beta > 50%).\n"
    elif porosity_stats.get("pct_under_90", 0.0) > 0:
        text += "! WARNING: Low porosity (phi < 0.90, beta > 10%).\n"
    return text


def generate_fuel_block(
    layer_config: dict[str, Any], active_preset: dict[str, Any], env_params: Any
) -> str:
    name = (
        Path(layer_config["filename"])
        .name.replace(".las", "")
        .replace(".txt", "")
        .replace(".laz", "")
    )
    semantic_class = layer_config.get("semantic_class", "Canopy")
    bdf_filename = f"{name}.bdf"

    props = get_preset_class_props(active_preset, semantic_class)
    if not props:
        raise ValueError(
            f"Fuel class '{semantic_class}' not found in the active preset."
        )

    moisture = layer_config.get("moisture_fraction", 0.15)
    sv_ratio = layer_config.get("sv_ratio", 3588.0)
    length = layer_config.get("length", 0.10)
    drag = layer_config.get("drag", props.get("drag", 1.2))

    raw_color = layer_config.get("color") or props.get("color", "FOREST GREEN")
    color = normalize_fds_color(raw_color)

    track_embers = safe_get(
        env_params, "track_embers", get_default("env_params", "track_embers", False)
    )
    track_str = "T" if track_embers else "F"
    ember_density = safe_get(
        env_params, "ember_density", get_default("env_params", "ember_density", 62.5)
    )
    ember_velocity = safe_get(
        env_params, "ember_velocity", get_default("env_params", "ember_velocity", 0.0)
    )

    cell_centered = layer_config.get("cell_centered", True)
    cell_centered_str = ".TRUE." if cell_centered else ".FALSE."

    voxel_count = layer_config.get("voxel_count")
    dynamic_bd_stats = layer_config.get("dynamic_bd_stats")
    nominal_bd = layer_config.get(
        "nominal_bd", props.get("default_bulk_density", props.get("nominal_bd"))
    )

    porosity_stats = layer_config.get("porosity_stats")
    if not porosity_stats and dynamic_bd_stats and "mean_phi" in dynamic_bd_stats:
        porosity_stats = dynamic_bd_stats

    metadata_comments = ""
    if voxel_count is not None:
        if dynamic_bd_stats:
            min_bd = dynamic_bd_stats.get("min_bd", 0.0)
            max_bd = dynamic_bd_stats.get("max_bd", 0.0)
            p_fl_bar = dynamic_bd_stats.get("p_fl_bar", 0.0)
            metadata_comments = (
                f"! Active Voxels: {voxel_count:,}\n"
                f"! Dynamic Bulk Density Range: [{min_bd:.2f}, {max_bd:.2f}] kg/m^3 (Mean micro-occupancy: {p_fl_bar:.1f})\n"
            )
            metadata_comments += _format_porosity_comments(
                porosity_stats, is_dynamic=True
            )
        else:
            bd_val = layer_config.get("bulk_density", nominal_bd)
            if bd_val is not None:
                metadata_comments = (
                    f"! Active Voxels: {voxel_count:,}\n"
                    f"! Nominal Bulk Density: {bd_val:.2f} kg/m^3\n"
                )
                metadata_comments += _format_porosity_comments(
                    porosity_stats, is_dynamic=False
                )
            else:
                metadata_comments = f"! Active Voxels: {voxel_count:,}\n"

    block = f"""! --- {semantic_class.upper()}: {name} ---
{metadata_comments}&SURF ID                      = '{name} surface'
      MATL_ID(1,1)            = 'GENERIC VEGETATION'
      MATL_MASS_FRACTION(1,1) = 1.0
      MOISTURE_FRACTION       = {moisture}
      SURFACE_VOLUME_RATIO    = {sv_ratio}
      LENGTH                  = {length}
      GEOMETRY                = 'CYLINDRICAL' /

&PART ID='{name}', DRAG_COEFFICIENT={drag}, SAMPLING_FACTOR=1, SURF_ID='{name} surface'
      QUANTITIES='PARTICLE TEMPERATURE','PARTICLE BULK DENSITY', STATIC=.TRUE., COLOR='{color}',
      EMBER_PARTICLE = {props["ember_particle"]}, EMBER_DENSITY_THRESHOLD={ember_density}, EMBER_VELOCITY_THRESHOLD={ember_velocity}, TRACK_EMBERS={track_str} /

&INIT PART_ID='{name}', CELL_CENTERED={cell_centered_str}, BULK_DENSITY_FILE='{bdf_filename}' /\n
"""
    return block


def get_static_boilerplate(track_embers: bool = False) -> str:
    char_density = 125.0 if track_embers else 300.0
    ash_density = 5.0 if track_embers else 67.0

    return f"""
!! STATIC MATERIALS AND REACTIONS
&SPEC ID='FUEL VAPOR', FORMULA='C2.10H6.20O2.16' /
&SPEC ID='WATER VAPOR' /
&REAC FUEL='FUEL VAPOR', C=2.10, H=6.20, O=2.16, SOOT_YIELD=0.01, HEAT_OF_COMBUSTION=17425., IDEAL=T /

&MATL ID                    = 'GENERIC VEGETATION'
      DENSITY               = 500.
      CONDUCTIVITY          = 0.2
      SPECIFIC_HEAT_RAMP    = 'c_v'
      A                     = 1040.
      E                     = 61041.
      NU_SPEC               = 0.75
      SPEC_ID               = 'FUEL VAPOR'
      NU_MATL               = 0.25
      MATL_ID               = 'CHAR'
      HEAT_OF_REACTION      = 418. /

&MATL ID                    = 'CHAR'
      DENSITY               = {char_density:.1f}
      CONDUCTIVITY          = 0.052
      SPECIFIC_HEAT_RAMP    = 'c_v'
      SURFACE_OXIDATION_MODEL = T
      A                     = 465.
      E                     = 68000.
      SPEC_ID               = 'PRODUCTS','AIR'
      NU_SPEC               = 8.13,-7.17
      MATL_ID               = 'ASH'
      NU_MATL               = 0.04
      HEAT_OF_REACTION      = -25000. /

&MATL ID                    = 'ASH'
      DENSITY               = {ash_density:.1f}
      CONDUCTIVITY          = 0.1
      SPECIFIC_HEAT_RAMP    = 'c_v' /

&MATL ID                    = 'SOIL'
      DENSITY               = 1500.
      CONDUCTIVITY          = 0.2
      SPECIFIC_HEAT         = 2.0 /

&RAMP ID='c_v', T=  0., F=1.1 /
&RAMP ID='c_v', T=200., F=2.0 /
&RAMP ID='c_v', T=800., F=2.0 /

"""


def generate_bfm_surf(
    ground_fuels: Any,
    active_preset: dict[str, Any],
    litter_surfs: list[dict[str, Any]] | None = None,
    litter_vents: list[dict[str, Any]] | None = None,
) -> str:
    litter_active = safe_get(
        ground_fuels,
        "litter_active",
        get_default("ground_fuels", "litter_active", False),
    )

    if not litter_active:
        return ""

    mode = safe_get(ground_fuels, "litter_model_mode", "Uniform")
    litter_moisture = safe_get(
        ground_fuels,
        "litter_moisture",
        get_default("ground_fuels", "litter_moisture", 0.1),
    )
    litter_depth = safe_get(
        ground_fuels, "litter_depth", get_default("ground_fuels", "litter_depth", 0.05)
    )

    # Dynamic BFM tiles output for Model 1 or Model 2
    if mode != "Uniform" and litter_surfs and litter_vents:
        surf_str = (
            "!! DYNAMIC GROUND LITTER LAYER (1D Boundary Fuel Model Grid Tiles)\n"
        )
        for s in litter_surfs:
            surf_id = s["surf_id"]
            bd_val = s["bd_val"]
            m_frac = s.get("moisture", litter_moisture)
            th = s.get("thickness", litter_depth)
            sv = s.get("sv_ratio", 6000.0)
            drag_val = s.get("drag", 1.2)

            surf_str += f"""&SURF ID                        = '{surf_id}'
      COLOR                     = 'LIGHT SALMON 3'
      MATL_ID(1,1:1)            = 'GENERIC VEGETATION'
      MATL_ID(2,1)              = 'SOIL'
      THICKNESS(1:2)            = {th:.4f},0.1000
      MOISTURE_FRACTION(1)      = {m_frac:.4f}
      MASS_PER_VOLUME(1)        = {bd_val:.4f}
      DRAG_COEFFICIENT          = {drag_val:.1f}
      SURFACE_VOLUME_RATIO(1)   = {sv:.1f} /

"""
        surf_str += _format_vent_lines(litter_vents)

        return surf_str + "\n"

    # Uniform 1D BFM Output
    matl_idx = 1
    matls, moistures, sv_ratios, mass_per_vols, thicknesses = [], [], [], [], []

    props = active_preset.get("Litter", {})
    matls.append(f"MATL_ID({matl_idx},1) = 'GENERIC VEGETATION'")
    moistures.append(f"MOISTURE_FRACTION({matl_idx}) = {litter_moisture}")
    sv_ratios.append(
        f"SURFACE_VOLUME_RATIO({matl_idx}) = {props.get('sv_ratio', 6000.0)}"
    )
    mass_per_vols.append(
        f"MASS_PER_VOLUME({matl_idx}) = {safe_get(ground_fuels, 'litter_bd', get_default('ground_fuels', 'litter_bd', 15.0))}"
    )
    thicknesses.append(str(litter_depth))
    matl_idx += 1

    matls.append(f"MATL_ID({matl_idx},1) = 'SOIL'")
    thicknesses.append("0.2")

    drag_val = props.get("drag", 1.2)
    surf_str = "&SURF ID = 'Synthetic Ground Fuel',\n"
    surf_str += "      RGB = 101,67,33,\n"
    surf_str += f"      DRAG_COEFFICIENT = {drag_val:.1f},\n"
    surf_str += "      " + ",\n      ".join(matls) + ",\n"
    surf_str += "      " + ",\n      ".join(moistures) + ",\n"
    surf_str += "      " + ",\n      ".join(sv_ratios) + ",\n"
    surf_str += "      " + ",\n      ".join(mass_per_vols) + ",\n"
    surf_str += f"      THICKNESS(1:{matl_idx}) = " + ",".join(thicknesses) + " /\n\n"

    return surf_str


def _format_vent_lines(vents: list[dict[str, Any]], include_xyz: bool = False) -> str:
    """Formats a list of FDS VENT bounding boxes into valid FDS namelist lines."""
    lines = []
    for v in vents:
        xb = v["xb"]
        surf_id = v["surf_id"]
        xyz_suffix = f", XYZ={xb[0]:.2f},{xb[2]:.2f},{xb[4]:.2f}" if include_xyz else ""
        lines.append(
            f"&VENT XB={xb[0]:.2f},{xb[1]:.2f},{xb[2]:.2f},{xb[3]:.2f},{xb[4]:.2f},{xb[5]:.2f}, "
            f"SURF_ID='{surf_id}'{xyz_suffix} /\n"
        )
    return "".join(lines)


def generate_terrain_block(terrain_obsts: list[dict[str, Any]] | None) -> str:
    """Formats DTM terrain SURF template and coalesced solid OBST blocks."""
    if not terrain_obsts:
        return ""

    block = "!! DIGITAL TERRAIN MODEL (DTM) GEOMETRY\n"
    block += "&SURF ID='TERRAIN', MATL_ID='SOIL', THICKNESS=0.2000, RGB=139,115,85 /\n"
    for obs in terrain_obsts:
        xb = obs["xb"]
        surf_id = obs.get("surf_id", "TERRAIN")
        block += (
            f"&OBST XB={xb[0]:.2f},{xb[1]:.2f},{xb[2]:.2f},{xb[3]:.2f},"
            f"{xb[4]:.2f},{xb[5]:.2f}, SURF_ID='{surf_id}' /\n"
        )
    return block + "\n"


def generate_bbox_vent(base_bounds: list[float]) -> str:
    x_min, y_min, z_min, x_max, y_max, _z_max = base_bounds
    vent_str = "!! SYNTHETIC GROUND FUEL (Bounding Box)\n"
    vent_str += (
        f"&VENT XB={x_min:.2f},{x_max:.2f},{y_min:.2f},{y_max:.2f},{z_min:.2f},{z_min:.2f}, "
        f"SURF_ID='Synthetic Ground Fuel' /\n\n"
    )
    return vent_str


def generate_bare_soil_block(base_bounds: list[float]) -> str:
    """Generates a non-combustible bare SOIL ground surface when litter is disabled."""
    x_min, y_min, z_min, x_max, y_max, _z_max = base_bounds
    return (
        "!! BARE SOIL GROUND SURFACE (No Synthetic Litter)\n"
        "&SURF ID='Bare Soil', MATL_ID='SOIL', THICKNESS=0.2000, RGB=139,115,85 /\n"
        f"&VENT XB={x_min:.2f},{x_max:.2f},{y_min:.2f},{y_max:.2f},{z_min:.2f},{z_min:.2f}, "
        "SURF_ID='Bare Soil' /\n\n"
    )


def generate_ros_devc_block(forest_bounds: list[float], ign_pattern: str) -> str:
    x_min, y_min, z_min, x_max, y_max, z_max = forest_bounds
    ign_lower = ign_pattern.lower()

    devc_str = "!! RATE OF SPREAD (RoS) TRACKER LINES\n"
    fractions = [0.2, 0.4, 0.6, 0.8]

    if "west" in ign_lower or "east" in ign_lower:
        # Fire moves in X, lines parallel to X at 4 Y offsets
        stat = "MAXLOC X"
        dy = y_max - y_min
        for idx, frac in enumerate(fractions, 1):
            y_pos = y_min + (frac * dy)
            devc_str += f"&DEVC ID='RoS_Line_{idx}', QUANTITY='TEMPERATURE', SPATIAL_STATISTIC='{stat}', XB={x_min:.2f},{x_max:.2f},{y_pos:.2f},{y_pos:.2f},{z_min:.2f},{z_max:.2f} /\n"
    else:
        # Fire moves in Y (default), lines parallel to Y at 4 X offsets
        stat = "MAXLOC Y"
        dx = x_max - x_min
        for idx, frac in enumerate(fractions, 1):
            x_pos = x_min + (frac * dx)
            devc_str += f"&DEVC ID='RoS_Line_{idx}', QUANTITY='TEMPERATURE', SPATIAL_STATISTIC='{stat}', XB={x_pos:.2f},{x_pos:.2f},{y_min:.2f},{y_max:.2f},{z_min:.2f},{z_max:.2f} /\n"

    return devc_str + "\n"


def generate_dump_and_misc_block(output_params: Any) -> str:
    if not output_params:
        return ""

    restart_active = safe_get(output_params, "restart_active", False)
    dt_restart = safe_get(output_params, "dt_restart", 25.0)
    dt_hrr = safe_get(output_params, "dt_hrr", 0.1)
    dt_devc = safe_get(output_params, "dt_devc", 0.1)
    dt_part = safe_get(output_params, "dt_part", 0.1)

    block = "!! SIMULATION DUMP & CHECKPOINT CONTROL\n"
    if restart_active:
        block += f"&DUMP DT_RESTART={dt_restart:.2f}, DT_HRR={dt_hrr:.2f}, DT_DEVC={dt_devc:.2f}, DT_PART={dt_part:.2f} /\n"
        block += "&MISC RESTART=.FALSE. /\n\n"
    else:
        block += f"&DUMP DT_HRR={dt_hrr:.2f}, DT_DEVC={dt_devc:.2f}, DT_PART={dt_part:.2f} /\n\n"

    return block


def generate_output_blocks(
    output_params: Any, base_bounds: list[float], fuel_layers: list[dict[str, Any]]
) -> str:
    if not output_params:
        return ""

    x_min, y_min, z_min, _x_max, y_max, _z_max = base_bounds
    y_center = y_min + ((y_max - y_min) / 2)

    out_str = "!! REQUESTED OUTPUT DATA \n"

    if safe_get(output_params, "biomass"):
        out_str += "&BNDF QUANTITY='SURFACE DENSITY', MATL_ID='GENERIC VEGETATION' /\n"
        out_str += f"&DEVC ID='Total_Particles', QUANTITY='NUMBER OF PARTICLES', XYZ={x_min:.2f},{y_center:.2f},{z_min:.2f} /\n"
        for layer in fuel_layers:
            name = (
                Path(layer["filename"])
                .name.replace(".las", "")
                .replace(".txt", "")
                .replace(".laz", "")
            )
            out_str += f"&DEVC ID='{name}_Particles', QUANTITY='NUMBER OF PARTICLES', PART_ID='{name}', XYZ={x_min:.2f},{y_center:.2f},{z_min:.2f} /\n"
            out_str += f"&DEVC ID='{name}_Mass', QUANTITY='PARTICLE MASS', PART_ID='{name}', XYZ={x_min:.2f},{y_center:.2f},{z_min:.2f} /\n"

    if safe_get(output_params, "hrrpua"):
        out_str += "&BNDF QUANTITY='HRRPUA' /\n"

    if safe_get(output_params, "fire_arrival_time", False):
        out_str += "&BNDF QUANTITY='FIRE ARRIVAL TIME' /\n"

    # Multi-height Z slices & Y-center slice
    raw_slice_h = safe_get(output_params, "slice_heights", "1.0")
    z_slices = []
    if isinstance(raw_slice_h, (int, float)):
        z_slices = [float(raw_slice_h)]
    elif isinstance(raw_slice_h, str):
        for part in raw_slice_h.split(","):
            part_str = part.strip()
            if part_str:
                with contextlib.suppress(ValueError):
                    z_slices.append(float(part_str))
    if not z_slices:
        z_slices = [1.0]

    if safe_get(output_params, "flame"):
        out_str += f"&SLCF PBY={y_center:.2f}, QUANTITY='HRRPUV' /\n"
        for zh in z_slices:
            out_str += f"&SLCF PBZ={zh:.2f}, QUANTITY='HRRPUV' /\n"

    if safe_get(output_params, "temp"):
        out_str += f"&SLCF PBY={y_center:.2f}, QUANTITY='TEMPERATURE' /\n"
        for zh in z_slices:
            out_str += f"&SLCF PBZ={zh:.2f}, QUANTITY='TEMPERATURE' /\n"

    if safe_get(output_params, "wind"):
        out_str += f"&SLCF PBY={y_center:.2f}, QUANTITY='U-VELOCITY', VECTOR=.TRUE. /\n"
        out_str += f"&SLCF PBY={y_center:.2f}, QUANTITY='W-VELOCITY' /\n"
        for zh in z_slices:
            out_str += f"&SLCF PBZ={zh:.2f}, QUANTITY='VELOCITY', VECTOR=.TRUE. /\n"

    return out_str + "\n"


def assemble_fds_file(
    output_dir: str | Path,
    sim_name: str,
    base_bounds: list[float],
    sky_bounds: list[float],
    forest_bounds: list[float],
    nx: int,
    ny: int,
    nz: int,
    fuel_layers: list[dict[str, Any]],
    active_preset: dict[str, Any],
    env_params: Any,
    ground_fuels: Any,
    output_params: Any,
    domain_params: Any,
    base_voxel: float,
    litter_surfs: list[dict[str, Any]] | None = None,
    litter_vents: list[dict[str, Any]] | None = None,
    terrain_obsts: list[dict[str, Any]] | None = None,
    terrain_z_snap: np.ndarray | None = None,
) -> None:
    if len(base_bounds) != 6:
        raise ValueError("Base bounds array must contain exactly 6 coordinates.")
    if len(fuel_layers) == 0:
        raise ValueError("Assembler called with no fuel layers.")

    fds_path = Path(output_dir) / f"{sim_name}.fds"

    sim_time = safe_get(
        env_params, "sim_time", get_default("env_params", "sim_time", 240.0)
    )
    wind_dev = safe_get(
        env_params, "wind_dev_time", get_default("env_params", "wind_dev_time", 25.0)
    )
    total_time = sim_time + wind_dev

    ign_dur = safe_get(
        env_params, "ign_duration", get_default("env_params", "ign_duration", 30.0)
    )
    ign_pattern = safe_get(
        env_params,
        "ign_pattern",
        get_default("env_params", "ign_pattern", "Line: South Edge (y_min)"),
    )
    vent_width = safe_get(
        env_params, "vent_width", get_default("env_params", "vent_width", 1.0)
    )

    wind_speed = safe_get(
        env_params, "wind_speed", get_default("env_params", "wind_speed", 3.0)
    )
    wind_dir = safe_get(
        env_params, "wind_dir", get_default("env_params", "wind_dir", 15.0)
    )
    obukhov = safe_get(
        env_params, "obukhov", get_default("env_params", "obukhov", -350.0)
    )
    z0 = safe_get(env_params, "z0", get_default("env_params", "z0", 0.5))
    z_ref = safe_get(env_params, "z_ref", get_default("env_params", "z_ref", 10.0))
    hrrpua = safe_get(env_params, "hrrpua", get_default("env_params", "hrrpua", 500.0))

    x_min, y_min, z_min, x_max, y_max, _z_max = forest_bounds
    ign_x_min, ign_x_max = x_min, x_max
    ign_y_min, ign_y_max = y_min, y_min + vent_width

    if ign_pattern == "Line: North Edge (y_max)":
        ign_x_min, ign_x_max = x_min, x_max
        ign_y_min, ign_y_max = y_max - vent_width, y_max
    elif ign_pattern == "Line: East Edge (x_max)":
        ign_x_min, ign_x_max = x_max - vent_width, x_max
        ign_y_min, ign_y_max = y_min, y_max
    elif ign_pattern == "Line: South Edge (y_min)":
        ign_x_min, ign_x_max = x_min, x_max
        ign_y_min, ign_y_max = y_min, y_min + vent_width
    elif ign_pattern == "Line: West Edge (x_min)":
        ign_x_min, ign_x_max = x_min, x_min + vent_width
        ign_y_min, ign_y_max = y_min, y_max
    elif ign_pattern == "Point: North-East Corner":
        ign_x_min, ign_x_max = x_max - vent_width, x_max
        ign_y_min, ign_y_max = y_max - vent_width, y_max
    elif ign_pattern == "Point: South-East Corner":
        ign_x_min, ign_x_max = x_max - vent_width, x_max
        ign_y_min, ign_y_max = y_min, y_min + vent_width
    elif ign_pattern == "Point: South-West Corner":
        ign_x_min, ign_x_max = x_min, x_min + vent_width
        ign_y_min, ign_y_max = y_min, y_min + vent_width
    elif ign_pattern == "Point: North-West Corner":
        ign_x_min, ign_x_max = x_min, x_min + vent_width
        ign_y_min, ign_y_max = y_max - vent_width, y_max

    with open(fds_path, "w", encoding="utf-8", newline="\n") as file:
        file.write(
            f"&HEAD CHID='{sim_name}', TITLE='TLS_to_FDS Generated Simulation' /\n"
        )
        file.write(f"&TIME T_END={total_time} /\n\n")

        file.write(
            generate_mesh_block(
                base_bounds, sky_bounds, nx, ny, nz, domain_params, base_voxel
            )
        )

        file.write("!! ENVIRONMENT & IGNITION\n")
        file.write(
            f"&WIND SPEED={wind_speed:.2f}, DIRECTION={wind_dir:.2f}, L={obukhov:.2f}, Z_0={z0:.2f}, Z_REF={z_ref:.2f} /\n\n"
        )

        if terrain_obsts:
            file.write(generate_terrain_block(terrain_obsts))

        file.write(
            f"&SURF ID='IGN FIRE', HRRPUA={hrrpua:.2f}, COLOR='RED', RAMP_Q='fireramp' /\n"
        )
        file.write(f"&RAMP ID='fireramp', T={wind_dev:.2f}, F=0.0 /\n")
        file.write(f"&RAMP ID='fireramp', T={wind_dev + 1.0:.2f}, F=1.0 /\n")
        file.write(f"&RAMP ID='fireramp', T={wind_dev + ign_dur:.2f}, F=1.0 /\n")
        file.write(
            f"&RAMP ID='fireramp', T={wind_dev + ign_dur + 1.0:.2f}, F=0.0 /\n\n"
        )

        ign_vents = None
        if terrain_z_snap is not None:
            from .litter_models import build_terrain_following_vents

            t_ny, t_nx = terrain_z_snap.shape
            tx_c = base_bounds[0] + (np.arange(t_nx) + 0.5) * base_voxel
            ty_c = base_bounds[1] + (np.arange(t_ny) + 0.5) * base_voxel
            ign_mask_x = (tx_c >= ign_x_min - 1e-6) & (tx_c <= ign_x_max + 1e-6)
            ign_mask_y = (ty_c >= ign_y_min - 1e-6) & (ty_c <= ign_y_max + 1e-6)
            ign_mask_2d = np.outer(ign_mask_y, ign_mask_x)
            if np.any(ign_mask_2d):
                ign_vents = build_terrain_following_vents(
                    ign_mask_2d,
                    terrain_z_snap,
                    base_bounds,
                    (base_voxel, base_voxel, base_voxel),
                    surf_id="IGN FIRE",
                )

        if ign_vents:
            file.write(_format_vent_lines(ign_vents, include_xyz=True) + "\n")
        else:
            file.write(
                f"&VENT XB={ign_x_min:.2f},{ign_x_max:.2f},{ign_y_min:.2f},{ign_y_max:.2f},{z_min:.2f},{z_min:.2f}, "
                f"SURF_ID='IGN FIRE', XYZ={ign_x_min:.2f},{ign_y_min:.2f},{z_min:.2f} /\n\n"
            )

        if ground_fuels and safe_get(
            ground_fuels,
            "litter_active",
            get_default("ground_fuels", "litter_active", False),
        ):
            file.write("!! BOUNDARY FUEL MODEL (LITTER / DUFF) \n")
            file.write(
                generate_bfm_surf(
                    ground_fuels, active_preset, litter_surfs, litter_vents
                )
            )
            mode = safe_get(ground_fuels, "litter_model_mode", "Uniform")
            if mode == "Uniform" or not (litter_surfs and litter_vents):
                if litter_vents:
                    file.write(
                        "!! SYNTHETIC GROUND FUEL (DTM Terrain-Following)\n"
                        + _format_vent_lines(litter_vents)
                        + "\n"
                    )
                else:
                    file.write(generate_bbox_vent(forest_bounds))
        elif ground_fuels and safe_get(
            ground_fuels,
            "soil_ground",
            get_default("ground_fuels", "soil_ground", True),
        ):
            file.write(generate_bare_soil_block(base_bounds))

        total_voxels = sum(
            layer.get("voxel_count", 0)
            for layer in fuel_layers
            if "voxel_count" in layer
        )
        if total_voxels > 0:
            file.write(
                f"!! DYNAMIC FUEL LAYERS (Total Active Voxels: {total_voxels:,})\n"
            )
        else:
            file.write("!! DYNAMIC FUEL LAYERS \n")
        file.writelines(
            generate_fuel_block(layer, active_preset, env_params)
            for layer in fuel_layers
        )

        if safe_get(env_params, "ros_tracking", False):
            file.write(generate_ros_devc_block(forest_bounds, ign_pattern))

        if output_params:
            file.write(generate_dump_and_misc_block(output_params))
            file.write(
                generate_output_blocks(output_params, forest_bounds, fuel_layers)
            )

        track_embers = safe_get(
            env_params, "track_embers", get_default("env_params", "track_embers", False)
        )
        file.write(get_static_boilerplate(track_embers=track_embers))

        file.write("&TAIL /\n")
