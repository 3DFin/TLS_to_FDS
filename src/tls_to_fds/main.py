"""
Main execution pipeline converting forest point clouds to FDS voxel configurations.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

import laspy
import numpy as np
from dendroptimized import voxelize as vox

from tls_to_fds import fds_builder, io_utils, spatial_utils


def run_pipeline(
    config: Any,
    log_callback: Callable[[str], None] = print,
    progress_callback: Callable[[int], None] | None = None,
) -> None:
    """
    Executes the 3D conversion pipeline to generate FDS computational domains.

    Args:
        config (Any): The runtime configuration (Dataclass from GUI, or Dict from YAML).
        log_callback (Callable): Function to redirect print statements to the GUI console.
        progress_callback (Callable): Function to update progress bar.

    Raises:
        AssertionError: If critical path or layer data is missing from the configuration.
    """

    def update_progress(percent: int):
        if progress_callback:
            progress_callback(percent)

    log_callback("Loading pipeline configurations...")
    update_progress(5)  # Immediate 5% progress so the user sees it moving

    # Using safe_get to support both Dataclasses (GUI) and Dictionaries (Terminal/YAML)
    input_dir_str = io_utils.safe_get(config, "input_directory")
    output_dir_str = io_utils.safe_get(config, "output_directory")
    fuel_layers = io_utils.safe_get(config, "fuel_layers", [])
    vox_size = io_utils.safe_get(
        config, "voxel_size", io_utils.get_default("runtime_config", "voxel_size", 0.2)
    )
    preset_name = io_utils.safe_get(config, "preset_name", "ponderosa_pine_summer")
    output_name = io_utils.safe_get(config, "output_filename", "model")

    # Pre-flight Checks
    if not input_dir_str:
        # Auto-fallback if all fuel layers provide existing filepaths
        all_paths = [
            item.get("filepath") or item.get("filename") for item in fuel_layers
        ]
        if all_paths and all(p and Path(p).exists() for p in all_paths):
            input_dir_str = str(Path(all_paths[0]).parent)
        else:
            raise ValueError("Input directory is missing from configuration.")
    if not output_dir_str:
        raise ValueError("Output directory is missing from configuration.")
    if not fuel_layers:
        raise ValueError("Fuel layers list cannot be empty.")

    # --- PRESET LOGIC ---
    if not preset_name or preset_name == "No forest presets found":
        log_callback("Error: Cannot generate FDS without a valid biome preset.")
        update_progress(0)
    try:
        log_callback(f"Loading biome properties from preset: {preset_name}.json")
        active_preset = io_utils.load_preset(preset_name)
    except Exception as e:
        log_callback(f"Failed to load preset: {e!s}")
        return

    input_dir = Path(input_dir_str)
    output_dir = Path(output_dir_str)
    # parents=True ensures it creates nested folders safely if they don't exist
    output_dir.mkdir(parents=True, exist_ok=True)

    # Load datasets
    datasets = []
    filenames = []
    bds = []

    # PROGRESS LOOP 1: Ingesting Data (10% to 30%)
    log_callback("Ingesting Forest Fuel Layers...")
    total_files = len(fuel_layers)

    for idx, item in enumerate(fuel_layers):
        # Calculate progress step for this file
        current_prog = 10 + int((idx / total_files) * 20)
        update_progress(current_prog)

        # Since fuel_layers is a List of Dictionaries, standard .get() applies here
        filename = item.get("filename")
        filepath = item.get("filepath")
        bulk_density = item.get("bulk_density")

        # Resolve point cloud file location:
        # 1. Explicit filepath if exists
        # 2. Filename if exists (absolute or relative to current working directory)
        # 3. Filename relative to input_dir
        # 4. Filepath basename relative to input_dir
        if filepath and Path(filepath).exists():
            path = Path(filepath)
        elif filename and Path(filename).exists():
            path = Path(filename)
        elif input_dir and filename and (input_dir / filename).exists():
            path = input_dir / filename
        elif input_dir and filepath and (input_dir / Path(filepath).name).exists():
            path = input_dir / Path(filepath).name
        else:
            path = (
                Path(filepath)
                if filepath
                else (input_dir / filename if filename else Path("unknown"))
            )

        display_name = Path(filename).name if filename else Path(str(filepath)).name
        log_callback(f"  -> Reading point cloud: {display_name}...")

        if path.exists():
            try:
                start_time = time.time()
                las = laspy.read(path)
                points_extracted = len(las.x)
                datasets.append(np.vstack((las.x, las.y, las.z)).transpose())
                filenames.append(display_name)
                bds.append(bulk_density)

                elapsed = time.time() - start_time
                log_callback(
                    f"     [SUCCESS] Extracted {points_extracted:,} points in {elapsed:.2f} seconds."
                )
            except Exception as e:
                log_callback(f"     Error reading {display_name}: {e!s}")
        else:
            log_callback(f"Warning: File not found {path}")

    if not datasets:
        log_callback("Error: No valid point cloud datasets loaded. Aborting pipeline.")
        update_progress(0)
        return

    # Extract optional configuration modules early so DTM bounds align with domain origin
    env_params = io_utils.safe_get(config, "env_params")
    ground_fuels = io_utils.safe_get(config, "ground_fuels")
    output_params = io_utils.safe_get(config, "output_params")

    # Coordinate Translation to Origin
    update_progress(30)
    log_callback("Normalizing spatial coordinates to the local origin (0,0,0)...")
    veg_min, veg_max = spatial_utils.get_global_min_max(datasets)
    raw_min = veg_min.copy()

    dtm_local = None
    dtm_path = io_utils.safe_get(ground_fuels, "dtm_path", "")
    if dtm_path and Path(dtm_path).exists():
        try:
            from tls_to_fds import litter_models

            dtm_raw = litter_models.load_dtm(dtm_path)
            if len(dtm_raw) > 0:
                veg_w = max(1.0, float(veg_max[0] - veg_min[0]))
                veg_h = max(1.0, float(veg_max[1] - veg_min[1]))

                in_global_xy = float(
                    np.mean(
                        (dtm_raw[:, 0] >= veg_min[0] - 2.0)
                        & (dtm_raw[:, 0] <= veg_max[0] + 2.0)
                        & (dtm_raw[:, 1] >= veg_min[1] - 2.0)
                        & (dtm_raw[:, 1] <= veg_max[1] + 2.0)
                    )
                )
                in_local_xy = float(
                    np.mean(
                        (dtm_raw[:, 0] >= -2.0)
                        & (dtm_raw[:, 0] <= veg_w + 2.0)
                        & (dtm_raw[:, 1] >= -2.0)
                        & (dtm_raw[:, 1] <= veg_h + 2.0)
                    )
                )

                dtm_z_min = float(np.min(dtm_raw[:, 2]))
                if in_global_xy >= in_local_xy and in_global_xy > 0.0:
                    if abs(float(veg_min[2]) - dtm_z_min) <= 100.0:
                        raw_min[2] = min(float(veg_min[2]), dtm_z_min)
                        dtm_local = dtm_raw[:, :3] - raw_min
                    else:
                        dtm_local = np.column_stack(
                            [
                                dtm_raw[:, 0] - raw_min[0],
                                dtm_raw[:, 1] - raw_min[1],
                                dtm_raw[:, 2] - dtm_z_min,
                            ]
                        )
                else:
                    dtm_local = dtm_raw[:, :3].copy()
                    if dtm_z_min < 0.0:
                        dtm_local[:, 2] -= dtm_z_min

                log_callback(
                    f"     [DTM TERRAIN] Loaded {len(dtm_local):,} ground points "
                    f"(local Z: {np.min(dtm_local[:, 2]):.2f} - {np.max(dtm_local[:, 2]):.2f} m)."
                )
        except Exception as e:
            log_callback(
                f"     [DTM Warning] Could not load DTM file ({dtm_path}): {e}. Using flat ground at Z=0."
            )
            dtm_local = None

    translated_datasets = [d - raw_min for d in datasets]

    # PROGRESS LOOP 2: Voxelization (30% to 70%)
    log_callback("Executing 3D spatial voxelization...")
    voxels = []

    for idx, (d, name) in enumerate(zip(translated_datasets, filenames)):
        # Calculate progress step for this voxelization
        current_prog = 30 + int((idx / total_files) * 40)
        update_progress(current_prog)

        start_time = time.time()
        layer_cfg = fuel_layers[idx] if idx < len(fuel_layers) else {}
        is_dynamic_bd = io_utils.safe_get(layer_cfg, "dynamic_bd", False)
        nominal_bd = bds[idx]
        runtime_cfg = (
            config.get("runtime_config", {}) if isinstance(config, dict) else {}
        )
        ref_vox_size = io_utils.safe_get(runtime_cfg, "reference_voxel_size", 0.20)

        if is_dynamic_bd:
            sim_coords, bd_array, bd_stats = (
                spatial_utils.compute_dynamic_voxel_bulk_densities(
                    d,
                    vox_size,
                    nominal_bd=nominal_bd,
                    reference_voxel_size=ref_vox_size,
                )
            )
            v_data = sim_coords
            bds[idx] = bd_array
            elapsed = time.time() - start_time
            ref_info = (
                f", ref {bd_stats['reference_voxel_size']:.2f}m -> eff mean BD {bd_stats['effective_nominal_bd']:.2f} kg/m³"
                if abs(bd_stats["effective_nominal_bd"] - nominal_bd) > 1e-3
                else ""
            )
            log_callback(
                f"     [DYNAMIC BD] {name}: 2-stage micro-voxelization (1cm) -> {len(v_data):,} sim voxels (P_fl_bar={bd_stats['p_fl_bar']:.1f} micro-voxels/sim-voxel, BD range: {bd_stats['min_bd']:.2f} - {bd_stats['max_bd']:.2f} kg/m³{ref_info}) in {elapsed:.2f}s."
            )
            layer_cfg["voxel_count"] = len(v_data)
            layer_cfg["dynamic_bd_stats"] = bd_stats
            layer_cfg["porosity_stats"] = bd_stats

            log_callback(
                f"     [POROSITY REPORT] {name}: Mean void fraction = {bd_stats['mean_phi'] * 100:.2f}%, "
                f"Min = {bd_stats['min_phi'] * 100:.2f}% (Packing ratio beta: {bd_stats['min_beta'] * 100:.2f}% - {bd_stats['max_beta'] * 100:.2f}%)."
            )
            if bd_stats["pct_under_50"] > 0:
                log_callback(
                    f"     [WARNING] {name}: Critical low porosity detected in {bd_stats['pct_under_50']:.1f}% of voxels (phi < 0.50, beta > 50%). "
                    f"FDS porous drag and radiation formulations may break down; consider modeling solid obstacles or reducing nominal bulk density."
                )
            elif bd_stats["pct_under_90"] > 0:
                log_callback(
                    f"     [WARNING] {name}: Low porosity detected in {bd_stats['pct_under_90']:.1f}% of voxels (phi < 0.90, beta > 10%). "
                    f"Vegetative drag and radiation subgrid models may be strained in dense cores."
                )
        else:
            v_data = vox(d, vox_size, vox_size, with_n_points=False)[0]
            elapsed = time.time() - start_time
            log_callback(
                f"     [SUCCESS] {name}: Generated {len(v_data):,} voxels in {elapsed:.2f} seconds."
            )
            layer_cfg["voxel_count"] = len(v_data)
            layer_cfg["nominal_bd"] = nominal_bd
            porosity_stats = spatial_utils.compute_porosity_stats(nominal_bd)
            layer_cfg["porosity_stats"] = porosity_stats

            log_callback(
                f"     [POROSITY REPORT] {name}: Uniform void fraction = {porosity_stats['mean_phi'] * 100:.2f}% "
                f"(Packing ratio beta = {porosity_stats['mean_beta'] * 100:.2f}%)."
            )
            if porosity_stats["pct_under_50"] > 0:
                log_callback(
                    f"     [WARNING] {name}: Critical low porosity detected (phi < 0.50, beta > 50%). "
                    f"FDS porous obstacle assumptions may break down."
                )
            elif porosity_stats["pct_under_90"] > 0:
                log_callback(
                    f"     [WARNING] {name}: Low porosity detected (phi < 0.90, beta > 10%)."
                )

        voxels.append(v_data)

    update_progress(75)

    # CALCULATE DOMAIN PADDING & ALIGNMENT ---
    log_callback("Calculating mathematically aligned Domain and Sky padding...")

    # We pull the raw mins/maxs of the translated voxels to build the padding around
    translated_min, translated_max = spatial_utils.get_global_min_max(voxels)
    if dtm_local is not None and len(dtm_local) > 0:
        translated_max = translated_max.copy()
        translated_max[2] = max(
            float(translated_max[2]), float(np.max(dtm_local[:, 2])) + vox_size
        )
    domain_params = io_utils.safe_get(config, "domain_params")

    # Capture the exact unpadded forest footprint (outer voxel boundaries)
    forest_bounds = [
        translated_min[0] - vox_size / 2.0,
        translated_min[1] - vox_size / 2.0,
        0.0,
        translated_max[0] + vox_size / 2.0,
        translated_max[1] + vox_size / 2.0,
        translated_max[2] + vox_size / 2.0,
    ]
    base_bounds, sky_bounds, nx, ny, nz = spatial_utils.calculate_nested_domain(
        translated_min, translated_max, domain_params, vox_size
    )

    terrain_z_cont, terrain_z_snap, terrain_obsts = None, None, None
    if dtm_local is not None and len(dtm_local) > 0:
        from tls_to_fds import litter_models

        terrain_z_cont, terrain_z_snap = litter_models.interpolate_dtm_to_grid(
            dtm_local, base_bounds, (vox_size, vox_size, vox_size)
        )
        terrain_obsts = litter_models.build_terrain_obstructions(
            terrain_z_snap, base_bounds, (vox_size, vox_size, vox_size)
        )
        log_callback(
            f"     [DTM TERRAIN] Interpolated surface onto {nx}x{ny} grid "
            f"({len(terrain_obsts)} coalesced TERRAIN blocks, Z={np.min(terrain_z_snap):.2f}..{np.max(terrain_z_snap):.2f} m)."
        )

    # Dynamic Litter BFM Processing (Model 1 or Model 2)
    litter_active = io_utils.safe_get(ground_fuels, "litter_active", False)
    litter_mode = io_utils.safe_get(ground_fuels, "litter_model_mode", "Uniform")
    litter_surfs, litter_vents = None, None

    if litter_active:
        log_callback(f"Processing Ground Litter Layer ({litter_mode})...")
        start_time = time.time()
        from tls_to_fds import litter_models

        litter_depth = io_utils.safe_get(ground_fuels, "litter_depth", 0.05)
        litter_moisture = io_utils.safe_get(ground_fuels, "litter_moisture", 0.10)
        num_bins = io_utils.safe_get(ground_fuels, "num_litter_bins", 10)
        grid_bounds_2d = (
            base_bounds[0],
            base_bounds[1],
            base_bounds[3],
            base_bounds[4],
        )

        if "Model 1" in litter_mode:
            tree_map_path = io_utils.safe_get(ground_fuels, "tree_map_path", "")
            base_bd = io_utils.safe_get(ground_fuels, "litter_bd", 15.0)
            min_bd = io_utils.safe_get(ground_fuels, "min_litter_bd", 2.0)
            alpha = io_utils.safe_get(ground_fuels, "decay_alpha", 0.5)

            tree_stems = np.array([])
            if tree_map_path and Path(tree_map_path).exists():
                try:
                    loaded_stems = litter_models.load_tree_map(tree_map_path)
                    if len(loaded_stems) > 0:
                        forest_w = forest_bounds[3] - forest_bounds[0]
                        forest_h = forest_bounds[4] - forest_bounds[1]

                        # Check how many stems fall directly within local plot dimensions [0, forest_w], [0, forest_h]
                        in_local_raw = np.mean(
                            (loaded_stems[:, 0] >= -0.5)
                            & (loaded_stems[:, 0] <= forest_w + 0.5)
                            & (loaded_stems[:, 1] >= -0.5)
                            & (loaded_stems[:, 1] <= forest_h + 0.5)
                        )

                        # Check how many stems fall within local plot when translated by raw_min
                        loaded_stems_trans = loaded_stems - raw_min[:2]
                        in_local_trans = np.mean(
                            (loaded_stems_trans[:, 0] >= -0.5)
                            & (loaded_stems_trans[:, 0] <= forest_w + 0.5)
                            & (loaded_stems_trans[:, 1] >= -0.5)
                            & (loaded_stems_trans[:, 1] <= forest_h + 0.5)
                        )

                        if in_local_trans > in_local_raw or (
                            in_local_raw < 0.8 and in_local_trans >= 0.5
                        ):
                            tree_stems = loaded_stems_trans
                            log_callback(
                                f"     [Model 1] Normalized {len(tree_stems)} tree stems from global coordinates (raw_min=[{raw_min[0]:.2f}, {raw_min[1]:.2f}]) to local domain."
                            )
                        else:
                            tree_stems = loaded_stems
                            log_callback(
                                f"     [Model 1] Loaded {len(tree_stems)} tree stems in local domain coordinates."
                            )
                    else:
                        log_callback(
                            "     [Model 1 Warning] Tree map contains 0 tree coordinates. Using baseline bulk density."
                        )
                except Exception as e:
                    log_callback(
                        f"     [Model 1 Warning] Could not load tree map ({tree_map_path}): {e}. Using baseline bulk density."
                    )
                    tree_stems = np.array([])
            else:
                log_callback(
                    f"     [Model 1] No tree map file specified. Defaulting to baseline dry bulk density ({base_bd:.1f} kg/m³)."
                )

            m1 = litter_models.TreeDistanceLitterModel(
                tree_stems=tree_stems,
                base_bulk_density=base_bd,
                min_bulk_density=min_bd,
                alpha=alpha,
            )
            litter_2d = m1.compute_litter_distribution(
                grid_bounds_2d, (vox_size, vox_size)
            )

        elif "Model 2" in litter_mode:
            turnover = io_utils.safe_get(ground_fuels, "turnover_rate", 0.20)
            accum_yrs = io_utils.safe_get(ground_fuels, "accumulation_years", 3.0)
            sigma = io_utils.safe_get(ground_fuels, "dispersion_sigma", 1.5)
            decomp = io_utils.safe_get(ground_fuels, "decomposition_rate", 0.15)
            consump = io_utils.safe_get(ground_fuels, "consumption_rate", 1.0)

            m2 = litter_models.CanopyTurnoverLitterModel(
                turnover_rate=turnover,
                accumulation_time=accum_yrs,
                dispersion_sigma=sigma,
                decomposition_rate=decomp,
                consumption_rate=consump,
            )
            grid_3d = np.zeros((nz, ny, nx), dtype=float)
            if len(voxels) > 0 and len(voxels[0]) > 0:
                top_coords = np.asarray(voxels[0])
                ix = np.clip(
                    ((top_coords[:, 0] - base_bounds[0]) / vox_size).astype(int),
                    0,
                    nx - 1,
                )
                iy = np.clip(
                    ((top_coords[:, 1] - base_bounds[1]) / vox_size).astype(int),
                    0,
                    ny - 1,
                )
                iz = np.clip(
                    ((top_coords[:, 2] - base_bounds[2]) / vox_size).astype(int),
                    0,
                    nz - 1,
                )
                np.add.at(grid_3d, (iz, iy, ix), 1.0)

            litter_2d = m2.compute_litter_distribution(
                voxel_point_counts=grid_3d,
                voxel_sizes=(vox_size, vox_size, vox_size),
                nominal_canopy_bd=bds[0] if len(bds) > 0 else 1.5,
            )
        else:
            litter_2d = np.ones((ny, nx)) * io_utils.safe_get(
                ground_fuels, "litter_bd", 15.0
            )

        # Clamp dynamic litter distribution strictly to the unpadded forest_bounds footprint
        x_centers = base_bounds[0] + (np.arange(nx) + 0.5) * vox_size
        y_centers = base_bounds[1] + (np.arange(ny) + 0.5) * vox_size
        forest_mask_x = (x_centers >= forest_bounds[0]) & (
            x_centers <= forest_bounds[3]
        )
        forest_mask_y = (y_centers >= forest_bounds[1]) & (
            y_centers <= forest_bounds[4]
        )
        forest_mask_2d = np.outer(forest_mask_y, forest_mask_x)
        litter_2d[~forest_mask_2d] = 0.0

        # Export 2D litter spatial rasters (.tif, .asc, .png, .csv) cropped to plot footprint
        stems_overlay = (
            tree_stems if ("Model 1" in litter_mode and len(tree_stems) > 0) else None
        )
        litter_models.export_litter_rasters(
            litter_2d=litter_2d,
            litter_depth=litter_depth,
            domain_bounds=base_bounds,
            voxel_size=vox_size,
            output_dir=output_dir,
            forest_bounds=forest_bounds,
            litter_mode=litter_mode,
            prefix="litter",
            log_callback=log_callback,
            tree_stems=stems_overlay,
        )

        props = active_preset.get("Litter", {})
        sv_ratio = props.get("sv_ratio", 6000.0)

        if "Uniform" in litter_mode:
            if terrain_z_snap is not None:
                litter_vents = litter_models.build_terrain_following_vents(
                    forest_mask_2d,
                    terrain_z_snap,
                    base_bounds,
                    (vox_size, vox_size, vox_size),
                    surf_id="Synthetic Ground Fuel",
                )
                log_callback(
                    f"     [SUCCESS] Draped Uniform ground fuel across {len(litter_vents)} terrain-following VENT tiles in {time.time() - start_time:.2f} seconds."
                )
        else:
            litter_surfs, litter_vents = litter_models.build_litter_bfm_tiles(
                litter_2d=litter_2d,
                domain_bounds=base_bounds,
                voxel_sizes=(vox_size, vox_size, vox_size),
                litter_depth=litter_depth,
                litter_moisture=litter_moisture,
                sv_ratio=sv_ratio,
                num_bins=num_bins,
                terrain_z_snapped=terrain_z_snap,
            )
            elapsed = time.time() - start_time
            log_callback(
                f"     [SUCCESS] Discretized dynamic litter into {len(litter_surfs)} BFM classes and {len(litter_vents)} 2D VENT tiles in {elapsed:.2f} seconds."
            )

    # Technical File Exports
    update_progress(80)
    log_callback("Exporting FDS computational domain file (.fds)...")

    # Safely extract the optional FDS configuration modules
    env_params = io_utils.safe_get(config, "env_params")
    ground_fuels = io_utils.safe_get(config, "ground_fuels")
    output_params = io_utils.safe_get(config, "output_params")

    fds_builder.assemble_fds_file(
        output_dir=output_dir,
        sim_name=output_name,
        base_bounds=base_bounds,
        sky_bounds=sky_bounds,
        forest_bounds=forest_bounds,
        nx=nx,
        ny=ny,
        nz=nz,
        fuel_layers=fuel_layers,
        active_preset=active_preset,
        env_params=env_params,
        ground_fuels=ground_fuels,
        output_params=output_params,
        domain_params=domain_params,
        base_voxel=vox_size,
        litter_surfs=litter_surfs,
        litter_vents=litter_vents,
        terrain_obsts=terrain_obsts,
        terrain_z_snap=terrain_z_snap,
    )

    # PROGRESS LOOP 3: Fortran Exports (85% to 95%)
    log_callback("Generating Fortran Binary Data Files (.bdf) for FDS...")
    for idx, (name, vox_data, bd) in enumerate(zip(filenames, voxels, bds)):
        current_prog = 85 + int((idx / total_files) * 10)
        update_progress(current_prog)

        clean_name = Path(name).stem
        start_time = time.time()
        io_utils.generate_fortran(clean_name, vox_data, vox_size, bd, output_dir)
        elapsed = time.time() - start_time

        log_callback(
            f"     [SUCCESS] Exported {clean_name}.bdf in {elapsed:.2f} seconds."
        )

    # PROGRESS LOOP 4: 3D Pre-Simulation Scene Previews (Interactive HTML & PNG)
    try:
        from tls_to_fds import scene_visualizer

        log_callback("Generating 3D Pre-Simulation Scene Previews (HTML & PNG)...")
        all_coords_list = []
        all_bds_list = []

        for vox_data, bd_val in zip(voxels, bds):
            if len(vox_data) > 0:
                all_coords_list.append(np.asarray(vox_data))
                if isinstance(bd_val, np.ndarray):
                    all_bds_list.append(np.asarray(bd_val).ravel())
                else:
                    all_bds_list.append(np.full(len(vox_data), float(bd_val)))

        if all_coords_list:
            scene_coords = np.vstack(all_coords_list)
            scene_bds = np.concatenate(all_bds_list)
        else:
            scene_coords = np.empty((0, 3))
            scene_bds = np.empty((0,))

        ign_pattern = io_utils.safe_get(env_params, "ign_pattern", "North Edge")
        w_params = {
            "wind_speed": io_utils.safe_get(env_params, "wind_speed", 5.0),
            "wind_dir": io_utils.safe_get(env_params, "wind_dir", 15.0),
            "vent_width": io_utils.safe_get(env_params, "vent_width", 1.0),
        }

        total_domain_bounds = [
            base_bounds[0],
            base_bounds[1],
            base_bounds[2],
            base_bounds[3],
            base_bounds[4],
            sky_bounds[5],
        ]

        active_litter_2d = (
            litter_2d
            if (litter_active and "litter_2d" in locals() and np.any(litter_2d > 0))
            else None
        )
        active_litter_depth = litter_depth if "litter_depth" in locals() else 0.05

        scene_visualizer.generate_scene_previews(
            voxel_coords=scene_coords,
            bulk_densities=scene_bds,
            domain_bounds=total_domain_bounds,
            forest_bounds=forest_bounds,
            voxel_size=vox_size,
            ignition_boundary=ign_pattern,
            wind_params=w_params,
            preset_name=preset_name,
            output_dir=output_dir,
            log_callback=log_callback,
            litter_2d=active_litter_2d,
            litter_depth=active_litter_depth,
            terrain_z=terrain_z_cont,
        )
    except Exception as e:
        log_callback(f"Warning: 3D scene preview generation error: {e}")

    update_progress(100)
    log_callback(
        "<span style='color: #66bb6a;'><b>SUCCESS:</b> FDS Generation Complete!</span>"
    )

    # --- Generate Run Command ---
    fds_filename = f"{output_name}.fds"
    # Calculate how many CPUs this simulation requires
    mpi_x = io_utils.safe_get(
        domain_params, "mpi_x", io_utils.get_default("domain_params", "mpi_x", 2)
    )
    mpi_y = io_utils.safe_get(
        domain_params, "mpi_y", io_utils.get_default("domain_params", "mpi_y", 3)
    )
    has_sky = (
        1
        if io_utils.safe_get(
            domain_params,
            "top_pad",
            io_utils.get_default("domain_params", "top_pad", 20.0),
        )
        > 0
        else 0
    )
    total_processors = (mpi_x * mpi_y) + has_sky

    run_command = f"fds_local -p {total_processors} -o 1 {fds_filename}"

    # 1. Print to the GUI Console
    log_callback("-" * 40)
    log_callback("READY TO RUN! Execute this command in your FDS terminal:")
    log_callback(f"   {run_command}")
    log_callback("-" * 40)

    # 2. Save to a .txt file in the output directory
    cmd_file_path = output_dir / "run_command.txt"
    try:
        with open(cmd_file_path, "w") as cmd_file:
            cmd_file.write(
                "To run this simulation, open your terminal/command prompt in this directory and run:\n\n"
            )
            cmd_file.write(run_command)
    except Exception as e:
        log_callback(f"Warning: Could not write run_command.txt: {e}")


if __name__ == "__main__":
    # Fallback to loading standard yaml if run directly outside the GUI terminal
    import yaml

    with open("config.yaml") as f:
        cfg = yaml.safe_load(f)
    run_pipeline(cfg)
