# TLS_to_FDS: Technical Documentation and User Manual

**Software Version**: 1.3.0  
**Documentation Version**: 1.3.0  
**Date**: December 2026  
**License**: GNU General Public License v3.0 (GPL-3.0)  

---

## License and Disclaimer

> **DISCLAIMER & WARRANTY**  
> This program comes with **ABSOLUTELY NO WARRANTY**. This is free software, and you are welcome to redistribute it under certain conditions. To see the full license terms, please visit [https://www.gnu.org/licenses/gpl-3.0.html](https://www.gnu.org/licenses/gpl-3.0.html). The license agreement may also be consulted directly within the **About** tab inside **TLS_to_FDS**.

---

## Summary

**TLS_to_FDS** is an open-source Python framework and desktop Graphical User Interface (GUI) that converts segmented ground-based 3D point clouds (from Terrestrial Laser Scanning or handheld/mobile LiDAR) into ready-to-run computational domains for the **NIST Fire Dynamics Simulator (FDS)**.

Numerical fire spread models such as FDS require spatially explicit 3D fuel grids alongside thermal, aerodynamic, and boundary parameters. Preparing these files by hand from remote-sensing data is slow and error-prone.

TLS_to_FDS automates the workflow by providing:
1. **C-Accelerated Two-Stage Voxelization**: Fast 1 cm micro-voxelization and resolution-anchored dynamic bulk density scaling, paired with porosity ($\phi$) diagnostics and warnings.
2. **DTM Terrain & 1D Boundary Fuel Model (BFM) Ground Fuels**: Uniform, Tree-Distance Decay (Model 1), and Canopy Turnover with Gaussian Dispersion (Model 2) ground-fuel models compiled into coalesced 2D `&VENT` tiles (falling back to non-combustible `Bare Soil` when litter is disabled). When a DTM is provided, terrain `&OBST` geometry is generated and ground/ignition `&VENT`s follow the terrain surface.
3. **Atmospheric, Ignition, and Firebrand Physics**: Monin-Obukhov wind profiles (`L`, `Z_0`, `Z_REF`), plot-snapped ignition geometries, and Lagrangian ember detachment/tracking with empirical char and ash density overrides.
4. **Automated Multi-Mesh MPI Partitioning & Diagnostics**: Parallel base meshes, coarse sky mesh placement, Rate of Spread trackers, `FIRE ARRIVAL TIME` boundary maps, `NUMBER OF PARTICLES` counters, multi-height slices, and restart checkpoints.
5. **Vectorized `.bdf` Exporter & 3D HTML Preview**: Zero-copy Fortran Binary Data (`.bdf`) output and standalone interactive Plotly 3D scene previews (`fds_scene_preview.html`).

---

## Table of Contents

1. [General Use and Workflow](#1-general-use-and-workflow)
2. [Input Files and Point Cloud Processing](#2-input-files-and-point-cloud-processing)
3. [Fuel Settings](#3-fuel-settings)
   - [3.1 Vegetation Layer Parameters](#31-vegetation-layer-parameters)
   - [3.2 Ground Fuels (Litter and Duff)](#32-ground-fuels-litter-and-duff)
4. [Fire and Wind Settings](#4-fire-and-wind-settings)
   - [4.1 Wind Field & Atmospheric Forcing](#41-wind-field--atmospheric-forcing)
   - [4.2 Atmospheric Boundary Layer Physics](#42-atmospheric-boundary-layer-physics)
   - [4.3 Ignition Boundary Setup](#43-ignition-boundary-setup)
   - [4.4 Ember Transport and Firebrand Physics](#44-ember-transport-and-firebrand-physics)
5. [Spatial Settings](#5-spatial-settings)
   - [5.1 Domain Padding and Canopy Enclosure](#51-domain-padding-and-canopy-enclosure)
   - [5.2 Parallel Multi-Mesh MPI Subdivisions](#52-parallel-multi-mesh-mpi-subdivisions)
6. [Output Settings & Diagnostics](#6-output-settings--diagnostics)
   - [6.1 Simulation Timing and Volumetric Outputs](#61-simulation-timing-and-volumetric-outputs)
   - [6.2 Rate of Spread (RoS) Tracking](#62-rate-of-spread-ros-tracking)
   - [6.3 Multi-Height Slice Planes](#63-multi-height-slice-planes)
   - [6.4 Simulation Restarts and Output Intervals](#64-simulation-restarts-and-output-intervals)
   - [6.5 Interactive 3D Pre-Simulation Scene Visualization](#65-interactive-3d-pre-simulation-scene-visualization)
7. [Computational Performance and Scalability Benchmark](#7-computational-performance-and-scalability-benchmark)
   - [7.1 Empirical Real TLS Dataset and Evaluation Environment](#71-empirical-real-tls-dataset-and-evaluation-environment)
   - [7.2 3D Voxel Scaling & Fortran Binary Streaming](#72-3d-voxel-scaling--fortran-binary-streaming)
   - [7.3 Ground Fuel Model Discretization & Vent Compression](#73-ground-fuel-model-discretization--vent-compression)
   - [7.4 Stage-by-Stage Computational Runtime Budget](#74-stage-by-stage-computational-runtime-budget)
8. [Scientific References](#8-scientific-references)
9. [Appendix A: Forest Biome Presets & Empirical Literature Reference](#9-appendix-a-forest-biome-presets--empirical-literature-reference)
10. [Appendix B: Generated Output Files Summary](#10-appendix-b-generated-output-files-summary)

---

## 1. General Use and Workflow

TLS_to_FDS features an intuitive desktop interface built with PySide6 (Qt6). The application follows a 7-step sequential workflow:

```
+-----------------------------------------------------------------------------------+
|                              TLS_to_FDS GUI WORKFLOW                              |
+-----------------------------------------------------------------------------------+
| 1. Select Input Directory  ---> Folder containing segmented .las / .laz files     |
| 2. Select Output Directory ---> Destination for .fds and .bdf binary outputs      |
| 3. Select Forest Preset    ---> Biome default properties (Ponderosa, Oak, etc.)   |
| 4. Configure Fuel Layers   ---> Assign point cloud files to fuel classes          |
| 5. Set Spatial & Mesh      ---> Resolution (dx), domain padding, MPI partitions   |
| 6. Set Wind & Ignition     ---> Speed, direction, ABL stability, ignition pattern |
| 7. Generate FDS Domain     ---> Assembles .fds master file and .bdf matrices      |
+-----------------------------------------------------------------------------------+
```

### Core Project Parameters

| GUI Parameter | UI Widget | Default Value | Description, Logic & Scientific Basis |
| :--- | :--- | :--- | :--- |
| **Input Directory** | `line_input_dir` | *Empty* | Optional default folder containing segmented `.las` or `.laz` point-cloud files. Individual layers can also be added from any folder via **Add Layer**. |
| **Output Directory** | `line_output_dir` | *Empty* | Destination folder where the master FDS script (`.fds`), Fortran voxel files (`.bdf`), litter rasters, and HTML preview are saved. |
| **Forest Preset** | `combo_preset` | `Ponderosa Pine Summer` | Built-in biome preset that populates editable combustion properties (Bulk Density, Moisture, Surface-to-Volume ratio, Element length, Drag) for each vegetation stratum. |

---

## 2. Input Files and Point Cloud Processing

TLS_to_FDS ingests pre-segmented ground-based 3D point clouds in `.las` or `.laz` format (one file per aerial fuel stratum). Optional auxiliary inputs for Model 1 tree maps (`.csv`, `.txt`, `.las`, `.laz`) and Digital Terrain Models (`.las`, `.laz`, `.csv`, `.txt`, `.xyz`, `.asc`, `.obj`) are loaded separately in the Ground Fuels panel.

### Input Modes
1. **Pre-Segmented Files (Current)**: Separate `.las`/`.laz` files corresponding to individual aerial fuel strata (e.g., `canopy.laz`, `shrubs.laz`, `trunks.laz`), which can be produced externally with tools such as 3DFoS *(Janvier et al., 2026)*.
2. **Planned — Integrated Semantic Segmentation**: Future versions aim to integrate automated point-cloud segmentation (3DFoS / Point Transformer V3; *Wu et al., 2023*) directly into the workflow.

---

## 3. Fuel Settings

Wildland fuels are heterogeneous, porous media whose physical and thermal characteristics dictate ignition probability, pyrolytic gas evolution, and fire spread. TLS_to_FDS converts 3D discrete point clouds into continuum porous media and surface boundary conditions in FDS by explicitly parameterizing fundamental **fuel properties**:

1. **Fuel Composition & Organic Content**: Chemical makeup (cellulose, hemicellulose, lignin) and dry organic mass vs. non-combustible mineral ash content, specified via FDS material definitions (`MATL_ID`).
2. **Moisture Content**: Dry-weight fuel moisture fraction ($M_f = m_{\text{water}}/m_{\text{dry}}$), dictating the thermal energy absorbed as latent heat during water vaporization prior to pyrolysis.
3. **Bulk Density**: Dry fuel mass per unit volume ($\rho_b$, $\text{kg/m}^3$), defining the dry combustible mass packed into each 3D vegetative voxel or ground boundary fuel cell.
4. **Fuel-Element Size & Shape**: Characteristic particle length ($L$, $\text{m}$) and **fuel-element shape (characterized by surface-to-volume ratio, $S/V = A/V$, $\text{m}^{-1}$)**. High $S/V$ fine fuels (grasses, foliage) exhibit rapid radiative absorption and fast surface pyrolysis, whereas low $S/V$ coarse fuels (stems, trunks) burn slower with sustained charring.
5. **Porosity & Packing Ratio**: Derived aerodynamic indicators calculated directly from voxel bulk density ($\beta = \rho_b / \rho_p$ and void fraction $\phi = 1 - \beta$, assuming solid particle density $\rho_p \approx 500\text{ kg/m}^3$), governing oxygen entrainment into the fuel bed, radiative attenuation, and drag.
6. **Unevenness in Fuel Distribution & Spatial Continuity**: Intra-canopy spatial heterogeneity, localized gaps, stem-centered decay gradients, and vertical/horizontal **continuity of fuel elements** (e.g., canopy fuel bridges connecting surface beds to overhead crowns).

### 3.1 Vegetation Layer Parameters

Individual 3D point cloud strata (**Canopy layer**, **Surface layer**, **Trunks**) are loaded into the interactive **Fuel Layers Table** in the GUI. Ground fuels are represented separately on the ground boundary via the **Synthetic Litter Layer**. When a fuel class is assigned to a layer, its physical, thermal, and aerodynamic combustion properties are automatically populated from the selected **Forest Preset** JSON configuration file (e.g., *Ponderosa Pine Summer*, *European Mixed Forest*, etc.). Users can also manually customize or override any of these values directly in the table:

| Parameter | GUI Name | Default Value | Description, Logic & Scientific Basis |
| :--- | :--- | :--- | :--- |
| **Nominal Bulk Density** | `bd` | Layer dependent (0.5 – 25.0 kg/m³) | Dry fuel mass per unit volume ($\text{kg/m}^3$). Represents overall bulk density and packing ratio ($\beta = \rho_b / \rho_p$) of the fuel layers. *(Ref: Rothermel, 1972)*. |
| **Moisture Content** | `moisture` | Fraction (0.10 – 0.30) | Dry-weight moisture fraction $M_f = \frac{m_{\text{water}}}{m_{\text{dry}}}$. Controls latent heat of vaporization during thermal degradation. *(Ref: Van Wagner, 1977)*. |
| **Surface-to-Volume Ratio** | `sv_ratio` | 500 – 8000 m⁻¹ | Governs **fuel-element shape (characterized by surface to volume ratio, $S/V = A/V$)**. Controls radiative absorption, pyrolytic gas evolution, and surface area exposed to oxygen. High $S/V$ (grass) ignites faster than low $S/V$ (stems). *(Ref: Catchpole & de Mestre, 1986)*. |
| **Particle Length** | `length` | 0.10 – 0.50 m | Characteristic **fuel-element size** ($L$). Used in FDS drag and radiative transfer formulations for particles. |
| **Drag Coefficient** | `drag` | `1.2` | Aerodynamic drag coefficient ($C_d$) of porous vegetative obstacles. Standardized to cylinder cross-flow model default ($C_d = 1.2$). Governed by fuel porosity, fuel-element shape and particle length. *(Ref: Mell et al., 2007; NIST FDS User's Guide)*. |
| **Dynamic BD** | `dynamic_bd` | `True` | Toggles 2-stage micro-voxelization dynamic bulk density imputation. Captures the **unevenness in fuel distribution** and spatial **continuity of fuel elements** based on local micro-voxel occupancy ($1\text{ cm}$) while preserving total dry fuel mass. |

#### 2-Stage Voxelization Dynamic Bulk Density Imputation
To capture intra-canopy foliage clustering, gaps, and crown structure while reducing point-density bias from scan overlaps, beam divergence, and range attenuation, TLS_to_FDS uses a **two-stage voxelization algorithm**:

1. **Stage 1 (1 cm Micro-Voxelization)**: Each aerial layer's point cloud is pre-voxelized at `sub_voxel_size = 0.01 m` (1 cm) using C-accelerated spatial hashing (`dendroptimized`). Overlapping returns within the same $1\text{ cm}^3$ cube collapse into a single occupied micro-voxel centroid.
2. **Stage 2 (Simulation Voxelization & Occupancy Count $P_v$)**: Those unique 1 cm centroids are aggregated onto the FDS simulation grid ($\Delta x = \text{voxel\_size}$). The count of occupied 1 cm sub-voxels inside simulation cell $v$ is recorded as $P_v$.
3. **Stage 3 (Reference-Resolution Anchoring & Scaling)**: Because coarser grids enclose more empty air than finer grids, total target mass is anchored to a reference resolution (`reference_voxel_size = 0.20 m`, where $V_{\text{ref}} = N_{\text{ref}} \cdot \Delta x_{\text{ref}}^3$ and $M_{\text{target}} = V_{\text{ref}} \cdot \text{BD}_{\text{nominal}}$). The resolution-adjusted mean bulk density is $\bar{\rho}_{\text{eff}} = \text{BD}_{\text{nominal}} \cdot (V_{\text{ref}} / V_{\text{active}})$ (equal to $\text{BD}_{\text{nominal}}$ when $\Delta x = 0.20\text{ m}$). Using the layer mean micro-occupancy $\bar{P}_{fl} = \frac{1}{N_{fl}} \sum_{v=1}^{N_{fl}} P_v$, raw per-voxel density is:
   $$\text{BD}_v^{\text{raw}} = \bar{\rho}_{\text{eff}} \cdot \left( \frac{P_v}{\bar{P}_{fl}} \right)$$
4. **Stage 4 (Safety Bounds & Mass Preservation)**: Extreme outliers are clamped relative to $\bar{\rho}_{\text{eff}}$:
   $$\text{BD}_v^{\text{clamped}} = \max\left( 0.05 \cdot \bar{\rho}_{\text{eff}}, \, \min\left( 4.0 \cdot \bar{\rho}_{\text{eff}}, \, \text{BD}_v^{\text{raw}} \right) \right)$$
   Values are then re-normalized so total dry fuel mass strictly equals $M_{\text{target}}$:
   $$\text{BD}_v = \text{BD}_v^{\text{clamped}} \cdot \left( \frac{N_{fl} \cdot \bar{\rho}_{\text{eff}}}{\sum_{v=1}^{N_{fl}} \text{BD}_v^{\text{clamped}}} \right)$$

#### Porosity Safeguards & Centered Particle Initialization
- **Cell-Centered Particles**: Generated `&INIT` blocks default to `CELL_CENTERED=.TRUE.` so each vegetative voxel maps to a single particle locked at its cell center, avoiding floating-point mass splitting across adjacent FDS cells.
- **Porosity & Packing-Ratio Checks**: For every aerial layer, TLS_to_FDS computes solid packing ratio $\beta = \rho_b / \rho_s$ and void fraction $\phi = 1 - \beta$ ($\rho_s = 500\text{ kg/m}^3$), logs a summary report, and writes audit comments directly into the `.fds` header. Cautionary warnings are raised when $\phi < 0.90$ ($\beta > 10\%$) and critical warnings when $\phi < 0.50$ ($\beta > 50\%$), where FDS subgrid porous-media assumptions begin to break down.

> [!NOTE]
> **Future Update**:
> The default clamping factors $[0.05, \, 4.0]$ prevent near-zero densities (which waste solver memory) and unphysically dense heat-sink cells. A planned update will offer data-driven statistical bounds alongside physical packing-ratio caps.

#### Vectorized Fortran Binary Data Format (.bdf) Export Architecture
In FDS, vegetative fuel matrices are read as unformatted Fortran sequential binary streams (`.bdf`). Each file contains:
1. **Header Records**:
   - **Record 1 (48 bytes)**: Computational bounding box $[X_{\text{min}}, X_{\text{max}}, Y_{\text{min}}, Y_{\text{max}}, Z_{\text{min}}, Z_{\text{max}}]$ as 6 double-precision floats (`float64`).
   - **Record 2 (24 bytes)**: Voxel cell dimensions $[\Delta x, \Delta y, \Delta z]$ as 3 double-precision floats (`float64`).
   - **Record 3 (4 bytes)**: Total active voxel count $N$ as a 32-bit integer (`int32`).
2. **Body Records (Per-Voxel Stream)**:
   - **Record $2i + 4$ (24 bytes)**: Voxel centroid coordinate vector $(x_i, y_i, z_i)$ (`float64`).
   - **Record $2i + 5$ (8 bytes)**: Local bulk density $\rho_i$ (`float64`).

Standard Fortran unformatted I/O wraps each logical record with 4-byte unsigned integer markers (`uint32`) denoting the record's byte length. In naive implementations, writing $N = 500,000$ voxels via per-element Python loops requires $1,000,000$ individual function calls, $1,000,000$ transient NumPy allocations, and hundreds of thousands of individual filesystem writes (taking $\approx 45$ seconds).

TLS_to_FDS eliminates this bottleneck using a **Zero-Copy Structured NumPy Interleaving Architecture**:
```python
dtype_voxel = np.dtype([
    ("tag_c1", "<u4"),       # 24 (4 bytes)
    ("coords", "<f8", (3,)),  # (X, Y, Z) centroid (24 bytes)
    ("tag_c2", "<u4"),       # 24 (4 bytes)
    ("tag_b1", "<u4"),       # 8 (4 bytes)
    ("bd", "<f8"),            # Bulk density (8 bytes)
    ("tag_b2", "<u4"),       # 8 (4 bytes)
])
```
The entire per-voxel payload ($48\text{ bytes/voxel}$) is generated in contiguous memory using vectorized array assignments and flushed to disk in **a single system write operation (`f.write()`)**. This achieves a **$\approx 1,000\times$ speedup** (sub-50 ms for 500,000+ voxels) with **100% byte-for-byte Fortran binary compliance**.

---

### 3.2 Ground Fuels (Litter and Duff)

#### Definitions & Physical Characteristics
- **Surface Litter Bed**: The upper, un-compacted ground fuel layer consisting of freshly deposited dead plant material, including conifer needles, broadleaf foliage, twigs, small branches ($\le 6\text{ mm}$ diameter), and reproductive structures (cones, seed pods). Litter beds are physically characterized by high porosity, low dry bulk density ($\rho_{\text{litter}} \approx 10 - 25\text{ kg/m}^3$), high surface-to-volume ratio ($S/V \approx 4000 - 9000\text{ m}^{-1}$), and rapid moisture exchange with atmospheric relative humidity.
- **FUTURE UPDATE: Duff Bed**: The underlying organic layer extending from the base of the litter bed down to mineral soil, composed of partially decomposed (fermentation layer) and highly decomposed (humus layer) organic material. Duff beds are characterized by higher bulk density ($\rho_{\text{duff}} \approx 40 - 150\text{ kg/m}^3$), lower $S/V$ ratio, high mineral ash content, and high water holding capacity.

#### Numerical Representation: 1D Boundary Fuel Model (BFM) Grid Tiles & DTM Terrain
Modeling thin surface fuel beds ($h \approx 0.01 - 0.05\text{ m}$) directly in 3D CFD grids ($\Delta z \approx 0.25 - 0.50\text{ m}$) creates severe numerical dilution: assigning a 5 cm litter bed of $15\text{ kg/m}^3$ to a 50 cm voxel reduces effective 3D bulk density tenfold ($\rho_{\text{3D}} = 1.5\text{ kg/m}^3$), causing under-predicted surface flame spread and artificial extinction.

TLS_to_FDS solves this by representing ground fuels as **1D Boundary Fuel Models (BFM)** mapped to 2D `&VENT` surface patches (`&SURF` with `GENERIC VEGETATION` over `SOIL`).
- **Flat Ground vs. DTM Terrain**: On flat plots, ground `&VENT`s sit on `Z = 0`. When an optional Digital Terrain Model (DTM) file is supplied, TLS_to_FDS interpolates the elevation surface onto the base mesh, generates coalesced solid `&OBST` terrain blocks (`SURF_ID='TERRAIN'`, `MATL_ID='SOIL'`), and drapes both ground-fuel and ignition `&VENT`s onto the top faces of those terrain blocks.
- **Bare Soil Fallback**: When **Add Litter Layer** is unchecked, TLS_to_FDS applies a non-combustible `Bare Soil` surface (`MATL_ID='SOIL'`, thickness `0.20 m`) to the ground boundary rather than leaving it as generic `INERT`.

| GUI Parameter | UI Widget | Default Value | Description, Logic & Scientific Basis |
| :--- | :--- | :--- | :--- |
| **Add Litter Layer** | `check_litter` | `False` | Toggles the 1D BFM ground litter layer. When unchecked, non-combustible `Bare Soil` (`MATL_ID='SOIL'`) is applied to the ground. |
| **Litter Model Mode** | `combo_litter_model` | `Uniform` | Chooses between `Uniform` (homogeneous load), `Model 1: Tree map and Distance Decay`, or `Model 2: Canopy Turnover and Fall Dispersion`. |
| **Depth (m)** | `spin_litter_depth` | `0.05 m` | Physical thickness of the surface litter bed ($h$). *(Ref: Albini, 1976)*. |
| **Bulk Density (kg/m³)** | `spin_litter_bd` | `15.0 kg/m³` | Baseline dry bulk density of the ground fuel bed. |
| **Moisture** | `spin_litter_moisture` | `0.10` (10%) | Surface fuel moisture fraction (dry-mass basis). |
| **Density Bins** | `spin_num_litter_bins` | `10` | Number of discrete bulk density classes (`Litter_Class_1` through `Litter_Class_N`) used to bin continuous spatial maps into coalesced `&VENT` patches. |
| **Tree Map Path** | `line_tree_map_path` | *Empty* | Path to CSV/TXT/LAS/LAZ file containing $(X, Y)$ stem coordinates for Model 1. |
| **Radial Decay Rate ($\alpha$)** | `spin_decay_alpha` | `0.5` | Exponential decay coefficient in Model 1 controlling how rapidly litter density drops with distance from stems. |
| **Min Litter Bulk Density** | `spin_min_litter_bd` | `2.0 kg/m³` | Background litter bulk density far from tree trunks in Model 1. |
| **Canopy Turnover Rate** | `spin_turnover_rate` | `0.20` (20%/yr) | Annual foliage/branch drop fraction shed from overhead canopy in Model 2. *(Ref: Keane, 2015)*. |
| **Accumulation Time** | `spin_accumulation_years` | `3.0 years` | Years of unburned litter accumulation or time since fire ($t$) in Model 2. |
| **Decomposition Rate ($k$)** | `spin_decomposition_rate` | `0.15 yr⁻¹` | Annual exponential decomposition decay coefficient ($k$) in Model 2 based on the Olson accumulation model. Prevents infinite accumulation by converging to steady-state carrying capacity $L/k$. *(Ref: Olson, 1963; Barber & Van Lear, 1984; Sánchez-López et al., 2026)*. |
| **Fire Consumption ($C$)** | `spin_consumption_rate` | `1.0` (100%) | Fraction of available surface litter consumed during prior fire ($0 \le C \le 1$). When $C < 1.0$, accounts for steady-state unburnt residual fuel carry-over from recurring fire return intervals. *(Ref: Sánchez-López et al., 2026)*. |
| **Dispersion Sigma ($\sigma$)** | `spin_dispersion_sigma` | `1.5 m` | Standard deviation (m) of the isotropic (omni-directional) 2D Gaussian kernel modeling multi-seasonal turbulent wind dispersion of falling canopy foliage. Guarantees mass conservation via normalization. *(Ref: Mell et al., 2026; McDanold et al., 2023 [DUET]; Sánchez-López et al., 2026)*. |
| **DTM File Path** | `line_dtm_path` | *Empty* | Optional Digital Terrain Model (`.las`, `.laz`, `.csv`, `.txt`, `.xyz`, `.asc`, `.obj`) used to generate solid `TERRAIN` `&OBST` blocks and drape ground fuel and ignition `&VENT`s (plus the 3D HTML preview) over real elevation. |

#### Scientific Ground Fuel Accumulation Models

##### 1. Uniform Litter Model
Applies a homogeneous bulk density ($\rho_{\text{litter}}$) and thickness ($h$) across the entire forest ground plane. Recommended for open grasslands, shrublands, or uniform plantation stands where spatial litter variations are negligible.

##### 2. Model 1: Tree Distance Decay Model
Models localized litter accumulation concentrated around tree trunks due to needle cast, branch fall, and bark shedding. Contributions from all tree stem locations $(x_k, y_k)$ decay exponentially with Euclidean distance $d_k(x,y) = \sqrt{(x - x_k)^2 + (y - y_k)^2}$ and are summed and capped at $1.0$:
$$\rho(x,y) = \rho_{\text{min}} + (\rho_0 - \rho_{\text{min}}) \cdot \min\!\left( 1.0, \, \sum_{k=1}^{N_{\text{stems}}} e^{-\alpha d_k(x,y)} \right)$$
where $\rho_0$ is the peak nominal litter bulk density near tree stems (`spin_litter_bd`, e.g. $15.0\text{ kg/m}^3$), $\rho_{\text{min}}$ is the background inter-stem litter bulk density far from tree trunks (`spin_min_litter_bd`, e.g. $2.0\text{ kg/m}^3$), and $\alpha$ is the radial spatial decay coefficient ($\text{m}^{-1}$).

##### 3. Model 2: Canopy Turnover, Annual Decomposition & Fall Dispersion Model
Calculates spatially explicit litter mass load ($W_{\text{litter}}$, $\text{kg/m}^2$) directly from overhead 3D canopy LiDAR point clouds and process-based ecological accumulation:
1. **Vertical Canopy Integration**: Integrates point-density corrected voxel bulk densities vertically to compute Canopy Fuel Load ($\text{CFL}$, $\text{kg/m}^2$):
   $$\text{CFL}(x,y) = \sum_{k=1}^{N_z} \rho_{\text{canopy}}(x,y,z_k) \cdot \Delta z$$
2. **Annual Deposition Rate**: Computes annual canopy litterfall production rate $L(x,y)$ ($\text{kg m}^{-2} \text{yr}^{-1}$):
   $$L(x,y) = \text{CFL}(x,y) \cdot k_{\text{turnover}}$$
3. **Olson Annual Decomposition & Fire Consumption Dynamics**: Applies the non-zero initial condition Olson fuel accumulation model *(Sánchez-López et al., 2026, Fire Ecology, Eq. 4)*:
   $$W_{\text{direct}}(x,y) = \frac{L(x,y)}{k}\left(1 - e^{-kt}\right) + (1 - C) B^{ss}(x,y) e^{-kt}$$
   where $k$ is the annual decomposition rate (`spin_decomposition_rate`, $\text{yr}^{-1}$), $t$ is the accumulation period (`spin_accumulation_years`, $\text{yr}$), $C$ is the fire consumption fraction (`spin_consumption_rate`, $0 \le C \le 1$), and $B^{ss}(x,y)$ is the pre-fire steady-state fuel load under recurring fire return intervals ($\text{FRI} = t$):
   $$B^{ss}(x,y) = \frac{L(x,y)}{k} \cdot \frac{1 - e^{-kt}}{1 - (1 - C) e^{-kt}}$$
   *(Note: When $C = 1.0$ (complete consumption), this reduces to the classic single-cycle Olson (1963) model: $W(x,y) = \frac{L(x,y)}{k}(1 - e^{-kt})$. In the limit $k \to 0$, it smoothly recovers the linear accumulation model $L(x,y) \cdot t$.)*
4. **Isotropic 2D Gaussian Wind Dispersion**: Models turbulent, multi-seasonal, omni-directional wind advection and dispersion of falling foliage during drop via a radially symmetric (isotropic) 2D Gaussian convolution:
   $$W_{\text{dispersed}}(x,y) = \iint W_{\text{direct}}(x', y') \cdot \frac{1}{2\pi \sigma^2} \exp\left( -\frac{(x-x')^2 + (y-y')^2}{2\sigma^2} \right) dx' dy'$$
   The dispersed load matrix is re-scaled to guarantee exact mass conservation ($\sum W_{\text{dispersed}} = \sum W_{\text{direct}}$) and clamped strictly to the forest footprint boundary.
   *(Note: This formulation assumes isotropic (omni-directional) dispersion, reflecting the time-integrated effect of variable seasonal wind gusts and turbulence over the multi-year accumulation period rather than a single unidirectional wind vector. This builds upon the mechanistic canopy litterfall dispersion principles established in models like DUET (McDanold et al., 2023) and empirical isotropic kernel smoothing (Sánchez-López et al., 2023, 2026)).*

##### Discrete Bounding Box Voxel/Vent Discretization
Continuous 2D spatial bulk density grids $\rho(x,y)$ are discretized into $N_{\text{bins}}$ discrete SURF classes. Contiguous cells sharing identical SURF classes are coalesced into rectangular 2D FDS `&VENT` patches via 2D scanline run coalescing, reducing total namelist entries in `.fds` files by up to 90% and accelerating CFD initialization.

##### Ground Fuel Spatial Raster Exports
When ground litter layers are generated (using Uniform, Model 1, or Model 2), TLS_to_FDS automatically exports 2D spatial raster grids, matrices, and visual heatmaps to the destination output folder for GIS analysis, numerical post-processing, and inspection:
- **`litter_bulk_density.tif`**: Standard GeoTIFF Raster Grid of 2D ground litter bulk density ($\text{kg/m}^3$). Features georeferenced spatial dimensions and native drag-and-drop compatibility with QGIS, ArcGIS, GDAL, and rasterio.
- **`litter_fuel_load.tif`**: Standard GeoTIFF Raster Grid of 2D surface fuel load ($W = \rho_{\text{litter}} \cdot h_{\text{litter}}$, $\text{kg/m}^2$).
- **`litter_bulk_density.png`**: High-resolution 2D visual heatmap preview displaying spatial axes in meters, colormap in $\text{kg/m}^3$, statistical metrics box (mean, min, max, std), and tree stem overlay coordinates (in Model 1).
- **`litter_fuel_load.png`**: High-resolution 2D visual heatmap preview displaying surface fuel load in $\text{kg/m}^2$.
- **`litter_bulk_density.csv`**: Plain-text CSV matrix of bulk density values ($\text{kg/m}^3$) for custom numerical scripting.
- **`litter_fuel_load.csv`**: Plain-text CSV matrix of surface fuel load values ($\text{kg/m}^2$) for custom numerical scripting.


---

## 4. Fire and Wind Settings

The **Fire and Wind Settings** module parameterizes atmospheric inflow dynamics, boundary layer velocity profiles, burner ignition geometry, and Lagrangian ember lofting kinetics.

---

### 4.1 Wind Field & Atmospheric Forcing

#### Physical & Numerical Basis
Wind forcing drives convective heat transfer ahead of the fire front, tilts flame structures, and accelerates rate of spread (RoS). In TLS_to_FDS, atmospheric wind is initialized at computational domain boundaries using open mesh inflow/outflow conditions (`&VENT MB='XMIN' /`, `&VENT MB='YMIN' /`, etc.) paired with logarithmic boundary layer velocity profiles.

To prevent numerical shocks and ensure realistic fire-atmosphere coupling:
- **Wind Development Time ($t_{\text{dev}}$)**: Fire simulations require a wind stabilization period prior to burner ignition. During $t_{\text{dev}}$, the CFD solver computes wind flow through the vegetative canopy obstacles, establishing logarithmic boundary layer turbulence and wake eddies across the domain before ignition begins.

| GUI Parameter | UI Widget | Default Value | Description, Logic & Scientific Basis |
| :--- | :--- | :--- | :--- |
| **Wind Development Time** | `spin_wind_dev` | `25.0 s` | Pre-ignition stabilization period ($t_{\text{dev}}$). Allows atmospheric boundary layer wind profiles to stabilize and traverse the domain before fire ignition commences. *(Ref: Simó-Martí et al., 2026)*. |
| **Wind Direction** | `spin_wind_dir` | `15.0º` | Meteorological wind origin direction: 0º (North), 90º (East), 180º (South), 270º (West, flowing East). |
| **Wind Speed** | `spin_wind_speed` | `3.0 m/s` | Reference wind speed ($U_{\text{ref}}$) defined at the Monin-Obukhov reference height (`Z_REF`). |

---

### 4.2 Atmospheric Boundary Layer Physics

#### Monin-Obukhov Similarity Theory Formulation
The atmospheric boundary layer (ABL) velocity profile $u(z)$ above the ground and through the canopy drag layer is parameterized via Monin-Obukhov Similarity Theory (MOST):
$$u(z) = \frac{u_*}{\kappa} \left[ \ln\left( \frac{z + z_0}{z_0} \right) - \psi_m\left( \frac{z}{L} \right) \right]$$
where $u_*$ is friction velocity, $\kappa = 0.41$ is the von Kármán constant, $z_0$ is aerodynamic roughness length, $L$ is the Obukhov length, and $\psi_m$ is the universal stability correction function.

In neutral atmospheric conditions ($|L| \to \infty$, e.g. $L = -500\text{ m}$), thermal stability effects vanish ($\psi_m = 0$), reducing the formulation to the classic logarithmic law of the wall:
$$u(z) = \frac{u_*}{\kappa} \ln\left( \frac{z + z_0}{z_0} \right)$$
This ensures that wind speed drops smoothly toward zero near the ground roughness height ($z_0$), preventing numerical pressure shocks at domain boundaries and establishing realistic vertical wind shear before ignition starts.

| GUI Parameter | UI Widget | Default Value | Description, Logic & Scientific Basis |
| :--- | :--- | :--- | :--- |
| **Obukhov Length ($L$)** | `spin_obukhov` | `-350.0 m` | Characterizes lower atmospheric thermal stability. $L < 0$ denotes unstable convective conditions (strong thermal updrafts); $L > 0$ denotes stable conditions; large $|L|$ (e.g. $-500\text{ m}$ or $\infty$) represents neutral stratification. *(Ref: Monin & Obukhov, 1954; FDS User Guide)*. |
| **Aerodynamic Roughness ($z_0$)** | `spin_z0` | `0.5 m` | Ground roughness length defining the height where logarithmic wind speed drops to zero. Standard Davenport-Wieringa terrain values: `0.03 m` (open grass), `0.25 m` (scattered trees), `0.5 m` (forest stands), `1.0 m` (closed forests). *(Ref: Wieringa, 1992)*. |
| **Wind Reference Height ($Z_{\text{ref}}$)** | `spin_z_ref` | `10.0 m` | Height above ground at which the specified wind speed (`SPEED`) is referenced in FDS `&WIND` (`Z_REF`). Adjust this when meteorological inputs come from a different anemometer height (e.g., 2 m or 6.1 m). |

---

### 4.3 Ignition Boundary Setup

#### Thermal Pyrolysis Initiation & Supported Ignition Geometries
Ignition is simulated using artificial surface burner vents (`&VENT SURF_ID='IGN FIRE'`) placed on the ground surface (`Z = 0` on flat terrain, or draped onto the snapped DTM elevation when a DTM is supplied). The burner emits a specified Heat Release Rate Per Unit Area ($\text{HRRPUA}$, $\text{kW/m}^2$) for a finite duration ($t_{\text{ign}}$), radiating sufficient thermal energy to heat nearby vegetative voxels past their pyrolytic degradation threshold ($\approx 300^\circ\text{C}$).

TLS_to_FDS automatically calculates burner coordinates based on the unpadded forest bounding box footprint, supporting 8 standard ignition patterns:

- **Full-Width Line / Edge Fires**:
  - `Line: South Edge (y_min)`: Full-width ignition strip along the southern domain boundary ($Y_{\text{min}}$).
  - `Line: North Edge (y_max)`: Full-width ignition strip along the northern domain boundary ($Y_{\text{max}}$).
  - `Line: West Edge (x_min)`: Full-width ignition strip along the western domain boundary ($X_{\text{min}}$).
  - `Line: East Edge (x_max)`: Full-width ignition strip along the eastern domain boundary ($X_{\text{max}}$).
- **Corner Point Fires**:
  - `Point: South-West Corner`: Concentrated burner at $(X_{\text{min}}, Y_{\text{min}})$. Simulates simultaneous head-fire and flank-fire development under oblique wind angles.
  - `Point: South-East Corner`: Concentrated burner at $(X_{\text{max}}, Y_{\text{min}})$.
  - `Point: North-West Corner`: Concentrated burner at $(X_{\text{min}}, Y_{\text{max}})$.
  - `Point: North-East Corner`: Concentrated burner at $(X_{\text{max}}, Y_{\text{max}})$.

| GUI Parameter | UI Widget | Default Value | Description, Logic & Scientific Basis |
| :--- | :--- | :--- | :--- |
| **HRRPUA** | `spin_hrrpua` | `534.0 kW/m²` | Heat Release Rate Per Unit Area for the ignition burner. Provides the thermal energy required to initiate fuel pyrolysis. *(Ref: Babrauskas, 1984; Mell et al., 2007)*. |
| **Ignition Duration** | `spin_ign_duration` | `3.0 s` | Duration the ignition burner stays at peak HRRPUA before ramping down. |
| **Ignition Vent Width** | `spin_vent_width` | `1.0 m` | Physical width of the ignition vent strip along the forest footprint boundary. |
| **Ignition Pattern** | `combo_ign_pattern` | `Line: South Edge (y_min)` | Geometric footprint of ignition: 4 edge line fires or 4 corner point burners. Snaps to the vegetation footprint at `Z = 0` (or along the DTM elevation surface). |

---

### 4.4 Ember Transport and Firebrand Physics

#### Lagrangian Particle Tracking & Material Density Overrides
Spotting caused by lofted firebrands is a primary driver of rapid wildfire propagation and crown fire acceleration. In FDS, `EMBER_PARTICLE = T` governs ember detachment using the density and velocity thresholds, while `TRACK_EMBERS` controls whether detached embers are tracked through the domain (`T`) or immediately removed upon lofting (`F`). Both threshold controls therefore remain editable regardless of the `Track Embers` toggle:

1. **Char & Ash Density Transitions**: When **Track Embers** is enabled, TLS_to_FDS applies empirical char and ash density overrides in the `&MATL` definitions:
   $$\rho_{\text{char}} = 125.0\text{ kg/m}^3 \quad \text{and} \quad \rho_{\text{ash}} = 5.0\text{ kg/m}^3$$
   (compared to default non-tracked values of $300.0\text{ kg/m}^3$ and $67.0\text{ kg/m}^3$), as established in empirical tree burning experiments *(Mell et al., 2026)*.
2. **Ember Lofting Thresholds**: As vegetation burns and mass is lost, particles meeting the **Ember Density Threshold** ($\rho_{\text{ember}} \le 62.5\text{ kg/m}^3$) can detach when local flow velocity exceeds the **Ember Velocity Threshold**. When `TRACK_EMBERS = T`, detached firebrands are advected downwind by the turbulent flow field.

| GUI Parameter | UI Widget | Default Value | Description, Logic & Scientific Basis |
| :--- | :--- | :--- | :--- |
| **Track Embers** | `check_track_embers` | `False` | Controls FDS `TRACK_EMBERS` (whether detached embers are transported downwind or removed immediately). When checked, applies empirical char ($\rho_{\text{char}} = 125.0\text{ kg/m}^3$) and ash ($\rho_{\text{ash}} = 5.0\text{ kg/m}^3$) density overrides. *(Ref: Mell et al., 2026)*. |
| **Ember Density Threshold** | `spin_ember_density` | `62.5 kg/m³` | Density threshold (`EMBER_DENSITY_THRESHOLD`) at which charring vegetation elements detach as embers. Always editable. |
| **Ember Velocity Threshold** | `spin_ember_velocity` | `0.0 m/s` | Local flow velocity threshold (`EMBER_VELOCITY_THRESHOLD`) required for firebrand breakaway. Always editable. *(Ref: Manzello et al., 2008)*. |

---

## 5. Spatial Settings

The **Spatial Settings** module handles computational domain geometry, outer buffer padding, boundary snapping, coarse sky mesh generation, and parallel multi-core grid partitioning.

---

### 5.1 Domain Padding and Canopy Enclosure

#### Vertically Nested Multi-Grid Domain
To avoid artificial boundary effects in the CFD flow field, TLS_to_FDS wraps the vegetation plot inside a padded, vertically nested mesh structure:
1. **Forest / Fire Core (Green in 3D preview)**: The unpadded footprint of the input vegetation point clouds. Ground litter rasters/vents are clipped to this footprint, and ignition lines or corner burners are placed along its edges.
2. **Lateral Padding & Base Meshes (Blue in 3D preview)**: Horizontal open-air padding around the forest core ensures inflow wind stabilizes before hitting vegetation and smoke plumes exit without artificial pressure feedback.
3. **Top Sky Mesh (Gray in 3D preview)**: Plume rise above dense canopies requires vertical clearance (typically $Z_{\text{max}} \ge 5 \times H_{\text{canopy}}$). A coarser upper sky mesh (`Sky_1`, e.g., $2\times$ or $3\times$ base cell size) saves cells while accommodating plume rise.

The embedded **FDS Domain Preview** panel in the Spatial tab updates live as you adjust the left-hand controls, while the modal **Domain Geometry Wizard** (`btn_wizard`) provides interactive sliders for experimenting with cell counts before applying values back to the form.

| GUI Parameter | UI Widget | Default Value | Description, Logic & Scientific Basis |
| :--- | :--- | :--- | :--- |
| **Lateral Padding** | `spin_lateral_pad` | `10.0 m` | Horizontal open-air buffer added around the Forest / Fire Core along both X and Y axes. |
| **Top Padding** | `spin_top_pad` | `20.0 m` | Vertical height of the coarse sky mesh (`Sky_1`) placed above the base domain. *(Ref: McGrattan et al., 2013)*. |
| **Sky Mesh Coarseness** | `combo_sky_mult` | `2x` | Grid coarsening factor for upper sky mesh (`2x`, `3x`, or `4x` base cell size). |
| **Domain Geometry Wizard** | `btn_wizard` | *N/A* | Opens the interactive 3D wizard dialog with sliders to optimize padding, sky multiplier, and MPI splits based on total cell counts. |

---

### 5.2 Parallel Multi-Mesh MPI Subdivisions

#### MPI Domain Decomposition
FDS uses Message Passing Interface (MPI) for domain decomposition, assigning individual 3D mesh blocks to separate CPU cores. TLS_to_FDS partitions the base domain along the X and Y axes into $\text{MPI}_X \times \text{MPI}_Y$ uniform sub-meshes, ensuring mesh boundaries align seamlessly with integer cell counts and coarse sky mesh boundaries.

| GUI Parameter | UI Widget | Default Value | Description, Logic & Scientific Basis |
| :--- | :--- | :--- | :--- |
| **MPI X Subdivisions** | `spin_mpi_x` | `2` | Number of mesh domain partitions along the X axis (`MPI_X`). |
| **MPI Y Subdivisions** | `spin_mpi_y` | `3` | Number of mesh domain partitions along the Y axis (`MPI_Y`). |

*Total Computational Meshes* = $(\text{MPI}_X \times \text{MPI}_Y) + 1_{\text{sky}}$ (e.g. $2 \times 3 = 6$ base meshes + 1 sky mesh = 7 parallel MPI processes).

---

## 6. Output Settings & Diagnostics

The **Output Settings** module controls total simulation duration, diagnostic slice planes, boundary heat release rate maps, rate of spread trackers, and simulation restart checkpoints.

---

### 6.1 Simulation Timing and Volumetric Outputs

#### Simulation Duration & Diagnostic File Exports
Located within the **Output Settings** tab in the GUI, users configure total run duration alongside 2D/3D diagnostic output controls:

- **Surface Heat Release Rate (`&BNDF HRRPUA`)**: Generates 2D maps of ground surface heat release rate to track fire front progress, flame residence time, and fireline intensity.
- **Volumetric HRR (`&SLCF HRRPUV`)**: Slices 3D heat release rate per unit volume ($\text{kW/m}^3$) to visualize flame geometry, tilt angle, and flame height.
- **Gas Temperature & Velocity Slices (`&SLCF`)**: Slices gas temperature ($^\circ\text{C}$) and velocity vectors ($u, v, w$) to analyze plume buoyancy, crown scorch risk, and wind-fire coupling.

| GUI Parameter | UI Widget | Default Value | Description, Logic & Scientific Basis |
| :--- | :--- | :--- | :--- |
| **Total Simulation Time** | `spin_sim_time` | `240.0 s` | Fire simulation duration in seconds (added on top of `wind_dev_time` to set FDS `T_END`). |
| **HRRPUA (Boundary File)** | `check_out_hrrpua` | `True` | Exports 2D ground surface heat release rate maps (`&BNDF QUANTITY='HRRPUA'`). |
| **Fire Arrival Time (BNDF)** | `check_out_fire_arrival` | `False` | Exports 2D boundary fire arrival time maps (`&BNDF QUANTITY='FIRE ARRIVAL TIME'`) for high-resolution domain-wide fire spread analysis. |
| **Volumetric HRR (Slice)** | `check_out_flame` | `True` | Exports mid-plane and horizontal slices of volumetric heat release rate (`&SLCF QUANTITY='HRRPUV'`) to visualize 3D flame geometry and flame height. |
| **Gas Temperature (Slice)** | `check_out_temp` | `True` | Exports mid-plane and horizontal gas temperature slices (`&SLCF QUANTITY='TEMPERATURE'`) for convective plume and crown scorch analysis. |
| **Wind Velocity (Slice)** | `check_out_wind` | `True` | Exports 2D velocity vector slices (`U-VELOCITY`, `W-VELOCITY`, and horizontal `VELOCITY`) to analyze wind-fire coupling and indrafts. |
| **Dry Biomass Tracking** | `check_out_biomass` | `False` | Tracks remaining dry fuel mass (`PARTICLE MASS`, `SURFACE DENSITY`) and active particle counts (`NUMBER OF PARTICLES` globally and per stratum) so users can verify initialization against the voxel counts logged in the `.fds` header and track burnout. |

---

### 6.2 Rate of Spread (RoS) Tracking

#### Transverse Temperature Front Arrival Trackers
To record exact fire front arrival times across the plot without manual post-processing, TLS_to_FDS can automatically insert 4 transverse device transect lines (`&DEVC`):
- Devices measure `MAXLOC X` or `MAXLOC Y` temperature statistics at 20%, 40%, 60%, and 80% span across the domain.
- Computes plot-scale Rate of Spread ($\text{m/s}$ or $\text{m/min}$) directly from device output time series.

| GUI Parameter | UI Widget | Default Value | Description, Logic & Scientific Basis |
| :--- | :--- | :--- | :--- |
| **Enable RoS Trackers** | `check_ros_tracking` | `False` | Generates 4 transverse device lines (`&DEVC`) measuring `MAXLOC X` or `MAXLOC Y` temperature statistics across domain span transects (at 20%, 40%, 60%, and 80% span). Automatically logs fire front arrival times across the plot. |

---

### 6.3 Multi-Height Slice Planes

#### Vertical Profiling Through Canopy Strata
Horizontal slice planes (`&SLCF`) can be requested at multiple vertical elevations $Z$:

| GUI Parameter | UI Widget | Default Value | Description, Logic & Scientific Basis |
| :--- | :--- | :--- | :--- |
| **Slice Heights (m)** | `line_slice_heights` | `"1.0"` | Comma-separated list of horizontal elevation planes (e.g. `0.5, 1.5, 2.5`) for multi-level `&SLCF` slice outputs. Enables vertical profiling of plume temperatures and horizontal wind speeds through understory and overstory canopy layers. |

---

### 6.4 Simulation Restarts and Output Intervals

Long wildfire runs on HPC clusters can save periodic restart checkpoints (`&DUMP DT_RESTART`) and tune how often FDS writes HRR, device, and particle output files:

| GUI Parameter | UI Widget | Default Value | Description & FDS Mapping |
| :--- | :--- | :--- | :--- |
| **Enable Simulation Restarts** | `check_restart_active` | `False` | Writes `DT_RESTART` inside `&DUMP` and `&MISC RESTART=.FALSE. /` so runs can be paused and resumed cleanly. |
| **Restart Interval** | `spin_dt_restart` | `25.0 s` | Interval in seconds between FDS restart checkpoint files (`DT_RESTART`). |
| **HRR Output Interval** | `spin_dt_hrr` | `0.1 s` | Sampling interval for global Heat Release Rate CSV output (`DT_HRR`). |
| **Device Output Interval** | `spin_dt_devc` | `0.1 s` | Sampling interval for `&DEVC` time-series output (`DT_DEVC`). |
| **Particle Output Interval** | `spin_dt_part` | `0.1 s` | Sampling interval for Lagrangian particle visualization files (`DT_PART`). |

---

### 6.5 Interactive 3D Pre-Simulation Scene Visualization

#### Pre-Flight Simulation Domain Inspection
Before launching expensive CFD runs, TLS_to_FDS automatically generates an interactive 3D HTML preview (`fds_scene_preview.html`) in the output directory. Built with Plotly 3D graphics, this file opens directly in any modern web browser.

#### Visual Components & Physics Features
1. **Volumetric Voxel Cubes (`go.Mesh3d`)**:
   - Voxels are rendered as 3D solid cubes colored on a continuous `YlOrRd` scale by per-voxel bulk density ($\text{kg/m}^3$).
   - Hover tooltips display voxel centroid coordinates $(X, Y, Z)$, cell size, and bulk density.

2. **1D BFM Ground Litter & DTM Surface Layer**:
   - The 2D ground litter bed is cropped to the unpadded forest footprint and rendered at $Z = 0$ on flat plots, or draped over the interpolated DTM elevation surface when a DTM file is provided.
   - Hover tooltips show position $(X, Y)$, elevation $Z$, bulk density ($\text{kg/m}^3$), fuel load ($\text{kg/m}^2$), and litter depth ($\text{cm}$).

3. **Ignition Footprint**:
   - The selected ignition pattern (any of the 4 edge lines or 4 corner burners) is drawn in red along the ground surface (draped over the DTM surface when present). *(In Model 1, tree stem overlays are plotted on the exported 2D `litter_*.png` and `litter_*.tif` maps.)*

4. **3D Inflow Wind Vector Arrow**:
   - A blue 3D wind vector arrow (`go.Scatter3d`) is placed near the domain boundary to confirm wind direction (degrees) and speed ($U_{\text{ref}}$).

5. **Forest Footprint & Outer Domain Wireframes**:
   - Inner dashed gray lines mark the unpadded forest footprint, while outer dotted blue lines mark the padded base domain and coarse sky mesh.

---

## 7. Computational Performance and Scalability Benchmark

To establish a baseline of operational efficiency for scientific and operational CFD fire simulations, `TLS_to_FDS` was benchmarked using empirical Terrestrial Laser Scanning (TLS) point clouds of a real forest stand.

### 7.1 Empirical Real TLS Dataset and Evaluation Environment

- **Study Site**: Sycan Marsh Preserve, Oregon, USA ($42^\circ 48'\text{ N}, 120^\circ 56'\text{ W}$).
- **Plot Dimensions**: $40 \times 40\text{ m}^2$ ($1,600\text{ m}^2$).
- **Species Composition**: Mature *Pinus ponderosa* (Ponderosa pine) overstory with bitterbrush (*Purshia tridentata*) and sagebrush understory.
- **Input Point Clouds**:
  - Canopy fuel stratum (`test_canopy_fuels.laz`): 2,597,582 points.
  - Surface shrub & understory stratum (`test_surface_fuels.laz`): 2,354,064 points.
  - **Total Raw TLS Returns**: **4,951,646 points**.
- **Combustion Preset**: `ponderosa_pine_summer.json` (literature-derived thermo-physical parameters).
- **Benchmark Hardware Profile**:
  - **Processor**: Intel Core i9 (32 logical threads)
  - **Memory**: 32 GB RAM
  - **Storage**: Solid-state NVMe storage
  - **Operating System**: Windows 11 (64-bit)
  - **Python Environment**: Python 3.13.5, NumPy 2.5.0, SciPy 1.18.0, laspy 2.7.0.

All benchmark trials were executed across $N = 3$ independent runs with high-resolution monotonic timers (`time.perf_counter()`), recording mean and standard deviation.

---

### 7.2 3D Voxel Scaling & Fortran Binary Streaming

CFD simulations in FDS are discretized into 3D grid cells of size $\Delta x$. As resolution refines, voxel count scales cubically ($N_v \propto \Delta x^{-3}$). The pipeline was evaluated across $\Delta x \in [0.10, 1.00]\text{ m}$:

| Grid Resolution $\Delta x$ (m) | Active Voxels $N_{\text{vox}}$ | Voxelization Time (s) | BDF Stream Write (ms) | BDF Throughput ($10^6$ vox/s) | BDF Bandwidth (MB/s) | Total Pipeline Time (s) |
|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| **1.00** | 1,573 | $0.279 \pm 0.010$ | $5.32 \pm 0.91$ | 0.30 | 13.6 | $0.287 \pm 0.010$ |
| **0.50** | 8,031 | $0.270 \pm 0.016$ | $4.17 \pm 0.73$ | 1.92 | 88.2 | $0.276 \pm 0.017$ |
| **0.30** | 26,306 | $0.272 \pm 0.012$ | $6.03 \pm 0.94$ | 4.37 | 199.9 | $0.281 \pm 0.012$ |
| **0.25** | 40,303 | $0.262 \pm 0.018$ | $6.08 \pm 0.54$ | 6.63 | 303.6 | $0.271 \pm 0.017$ |
| **0.20** | 67,002 | $0.282 \pm 0.028$ | $7.71 \pm 0.63$ | 8.69 | 397.6 | $0.293 \pm 0.027$ |
| **0.15** | 128,173 | $0.294 \pm 0.021$ | $11.33 \pm 1.00$ | 11.32 | 518.1 | $0.311 \pm 0.020$ |
| **0.10** | 303,365 | $0.276 \pm 0.012$ | $20.94 \pm 0.13$ | 14.49 | 663.1 | $0.307 \pm 0.013$ |

**Key Observations**:
1. **Algorithmic Invariance of Voxelization Time**: Voxelization time remained invariant at **$0.26\text{--}0.29\text{ seconds}$** despite active voxel counts increasing from 1,573 to 303,365 (a 192-fold increase). This invariance occurs because Stage 1 (1 cm C-accelerated spatial micro-hashing) indexes the 4.95 million points in $\mathcal{O}(N)$ linear time, collapsing multi-scan overlaps before destination grid assignment.
2. **High-Bandwidth Zero-Copy Fortran Binary Export**: Structured NumPy record interleaving matches FDS binary record tags directly, achieving streaming throughput of up to **14.49 million voxels/second** (**663.1 MB/s**). Exporting over 300,000 voxels takes only **20.94 ms**.

---

### 7.3 Ground Fuel Model Discretization & Vent Compression

Ground surface fuels are represented in FDS via 2D `&VENT` boundaries. Without optimization, defining individual vents for every surface cell creates enormous `.fds` files that stall the FDS text parser. `TLS_to_FDS` applies continuous density binning ($N_{\text{bins}}$) and horizontal row merging:

| Model Formulation | Bins $N_{\text{bins}}$ | Field Time (ms) | Row Tiling (ms) | Total Model (ms) | Generated `&VENT` Patches | Patch Compression (%) |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|
| **Model 1: Stem Distance Decay** | 2 | 1.12 | 0.90 | 2.02 | 45 | **99.89%** |
| | 5 | 0.96 | 1.17 | 2.13 | 150 | **99.62%** |
| | 10 | 0.98 | 1.16 | 2.14 | 328 | **99.18%** |
| | 20 | 0.96 | 1.40 | 2.36 | 587 | **98.53%** |
| | 50 | 0.96 | 1.78 | 2.74 | 1,050 | **97.38%** |
| | 100 | 0.99 | 2.28 | 3.27 | 1,554 | **96.11%** |
| **Model 2: Canopy Turnover + Wind** | 2 | 8.22 | 1.10 | 9.32 | 136 | **99.66%** |
| | 5 | 7.74 | 1.36 | 9.10 | 388 | **99.03%** |
| | 10 | 7.32 | 1.49 | 8.81 | 730 | **98.18%** |
| | 20 | 6.90 | 2.13 | 9.03 | 1,349 | **96.63%** |
| | 50 | 6.91 | 3.33 | 10.24 | 2,703 | **93.24%** |
| | 100 | 7.10 | 4.05 | 11.14 | 4,003 | **89.99%** |

**Key Observations**:
- **Execution Speed**: 2D ground litter calculation and vent tiling complete in **$2.0\text{--}3.3\text{ ms}$** for Model 1 and **$8.8\text{--}11.1\text{ ms}$** for Model 2.
- **Vent Compression**: Rectangle coalescing eliminates **$90.0\%\text{ to }99.9\%$** of redundant vents across all binning levels. At default settings ($N_{\text{bins}} = 10$), 40,000 raw cells collapse into only 328 to 730 vent patches.

---

### 7.4 Stage-by-Stage Computational Runtime Budget

Under default operational settings ($\Delta x = 0.20\text{ m}$, 67,002 3D voxels, Model 2 ground fuels, $N_{\text{bins}} = 10$ on 40,000 surface cells), the entire conversion pipeline completes in **0.703 seconds**:

| Pipeline Stage | Wall Clock Time (s) | Proportion (%) | Primary Optimization Vector |
|:---|:---:|:---:|:---|
| **Point Cloud Ingestion (`.laz`)** | 0.434 | 61.8% | C++ `lazrs` streaming decompressor |
| **3D Dynamic Voxelization** | 0.240 | 34.1% | C spatial micro-hashing ($\delta = 1\text{ cm}$) |
| **Fortran `.bdf` Stream Write** | 0.007 | 1.0% | Zero-copy NumPy record interleaving |
| **Litter BFM Discretization & Tiling** | 0.020 | 2.8% | 2D Gaussian FFT & adjacent-cell row merging |
| **FDS Master Script Assembly** | 0.002 | 0.3% | Pure string templating & namelist formatting |
| **Total End-to-End Pipeline** | **0.703** | **100.0%** | **Full Domain Ready for FDS Simulation** |

Over **95.9%** of the computational time is spent reading compressed point clouds and performing 1 cm micro-voxelization. All subsequent file generation and deck building operations take under 30 ms.

---

## 8. Scientific References

* **Albini, F.A. (1976)**. *Estimating wildfire behavior and effects*. USDA Forest Service General Technical Report INT-30, Intermountain Forest and Range Experiment Station, Ogden, Utah.
* **Alexander, M.E., Cruz, M.G., & Lopes, A.M.G. (2004)**. Recovering from an error in estimating canopy bulk density: evaluating crown fire potential. *Forest Science*, 50(5), 650–660.
* **Álvarez-González, J.G., Balboa-Murias, M.A., Merino, A., & Rodríguez-Soalleiro, R. (2010)**. Estimating crown biomass and canopy bulk density of *Pinus pinaster* and *Pinus radiata* stands in northwestern Spain. *Forest Ecology and Management*, 260(3), 390–401.
* **Babrauskas, V. (1984)**. Development of the cone calorimeter—A bench-scale heat release rate apparatus based on oxygen consumption. *Fire and Materials*, 8(2), 81–95.
* **Barber, B.L., & Van Lear, D.H. (1984)**. Weight loss and nutrient dynamics in decomposing woody loblolly pine logging slash. *Soil Science Society of America Journal*, 48(4), 906–910.
* **Catchpole, E.A., & de Mestre, A.J. (1986)**. Physical properties of forest fuels. *Australian Forestry*, 49(2), 106–111.
* **Cruz, M.G., Alexander, M.E., & Wakimoto, R.H. (2005)**. Development and testing of models for predicting crown fire rate of spread in conifer forest stands. *Canadian Journal of Forest Research*, 35(7), 1626–1639.
* **Fernandes, P.M., Luz, A., & Loureiro, C. (2009)**. Fuel modelling and fire behaviour in *Eucalyptus globulus* stands in Portugal. *Forest Ecology and Management*, 257(12), 2320–2330.
* **Gómez-Vázquez, I., Fernandes, P.M., & Álvarez-González, J.G. (2013)**. Canopy fuel characteristics and allometric equations for *Eucalyptus globulus* Labill. in Spain and Portugal. *Forest Systems*, 22(3), 485–496.
* **Gould, J.S., McCaw, W.L., Cheney, N.P., Ellis, P.F., Knight, I.K., & Sullivan, A.L. (2007)**. *Project Vesta: Fire in Dry Eucalypt Forest: Fuel Structure, Fuel Dynamics and Fire Behaviour*. Ensis-CSIRO, Canberra, ACT.
* **Janvier, R., Laino, D., Santin, C., Doerr, S., & Cabo, C. (2026)**. 3DFoS: 3D Forest Structure [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.20758368.
* **Kasischke, E.S., & Johnstone, J.F. (2005)**. Variation in postfire organic layer thickness in a black spruce forest in the interior of Alaska. *Canadian Journal of Forest Research*, 35(9), 2164–2177.
* **Keane, R.E. (2015)**. *Wildland fuel fundamentals and applications*. Springer Earth System Sciences, New York.
* **Manzello, S.L., Cleary, T.G., Shields, J.R., Maranghides, A., Mell, W.E., & Yang, J.C. (2008)**. On the characterization of embers generated from burning trees. *International Journal of Wildland Fire*, 17(2), 223–234.
* **McDanold, J.S., Linn, R.R., Jonko, A.K., Atchley, A.L., Goodrick, S.L., Hiers, J.K., Hoffman, C.M., Loudermilk, E.L., O'Brien, J.J., Parsons, R.A., Sieg, C.H., & Oliveto, J.A. (2023)**. DUET - Distribution of Understory using Elliptical Transport: a mechanistic model of leaf litter and herbaceous spatial distribution based on tree canopy structure. *Ecological Modelling*, 483, 110425.
* **McGrattan, K., Hostikka, S., McDermott, R., Floyd, J., Weinschenk, C., & Overholt, K. (2013)**. *Fire Dynamics Simulator User's Guide*. NIST Special Publication 1019, National Institute of Standards and Technology, Gaithersburg, Maryland.
* **Mell, W., Jenkins, M.A., Gould, J., & Cheney, P. (2007)**. A physics-based approach to modelling wildland fire spread. *International Journal of Wildland Fire*, 16(1), 1–22.
* **Mell, W., McNamara, D., Sánchez-Monroy, X., & Bova, A. (2026)**. Fire Dynamics Simulator and QUIC-fire simulations of the 2014 Camp Swift experiments. *International Journal of Wildland Fire*, 35, WF25104.
* **Mitsopoulos, I.D., & Dimitrakopoulos, A.P. (2007)**. Canopy fuel characteristics and potential crown fire behavior in Aleppo pine (*Pinus halepensis* Mill.) and Stone pine (*Pinus pinea* L.) forests. *Annals of Forest Science*, 64(3), 287–299.
* **Miyanishi, K., & Johnson, E.A. (2002)**. Process and patterns of duff consumption in the mixedwood boreal forest. *Canadian Journal of Forest Research*, 32(7), 1285–1295.
* **Molina, J.R., González-Caban, A., & Rodríguez y Silva, F. (2019)**. Flammability and fuel bed characterization of Mediterranean stone pine (*Pinus pinea*) and maritime pine (*Pinus pinaster*) stands. *Forest Ecology and Management*, 448, 117415.
* **Monin, A.S., & Obukhov, A.M. (1954)**. Basic laws of turbulent mixing in the surface layer of the atmosphere. *Trudy Geofizicheskogo Instituta Akademiya Nauk SSSR*, 24(151), 163–187.
* **Olson, J.S. (1963)**. Energy storage and the balance of producers and decomposers in ecological systems. *Ecology*, 44(2), 322–331.
* **Rothermel, R.C. (1972)**. *A mathematical model for predicting fire spread in wildland fuels*. USDA Forest Service Research Paper INT-115, Ogden, Utah.
* **Ruiz-González, A., Castedo-Dorado, F., Vega, J.A., Jiménez, E., Fernández-Alonso, J.M., & Álvarez-González, J.G. (2015)**. Modelling canopy fuel dynamics of maritime pine stands in north-west Spain. *International Journal of Wildland Fire*, 24(1), 92–102. https://doi.org/10.1071/WF14020
* **Sánchez-López, N., Hudak, A.T., Boschetti, L., Silva, C.A., Robertson, K., Loudermilk, E.L., Bright, B.C., Callaham, M.A., & Taylor, M.K. (2023)**. A spatially explicit model of tree leaf litter accumulation in fire maintained longleaf pine forests of the southeastern US. *Ecological Modelling*, 481, 110369.
* **Sánchez-López, N., Hudak, A.T., Xia, J., Robertson, K., Bright, B.C., Prichard, S., Nemens, D.G., Hawley, C., Loudermilk, E.L., Keane, R., Woodall, C.W., Mauro, F., Boschetti, L., Silva, C.A., & Cabo, C. (2026)**. Modeling tree crown-mediated accumulation of downed woody debris in fire-maintained longleaf pine forests of the southeastern US from laser scanning data. *Fire Ecology*, 22, 18.
* **Simó-Martí, D., Crespo-Peremarch, P., Torralba, J., Mell, W. & Ruiz, L.A. (2026)**. Integrating TLS-derived forest scenarios in FDS and sensitivity analysis of wind and fuel moisture on fire behavior. *Ecological Informatics* (under review).
* **Van Wagner, C.E. (1977)**. Conditions for start and spread of crown fire. *Canadian Journal of Forest Research*, 7(1), 23–34.
* **Wieringa, J. (1992)**. Updating the Davenport roughness classification for landscape terrain. *Journal of Wind Engineering and Industrial Aerodynamics*, 41(1-3), 357–368.
* **Wu, X., Jiang, L., Wang, P.-S., Liu, Z., Liu, X., Qiao, Y., Ouyang, W., He, T., & Zhao, H. (2023)**. Point Transformer V3: Simpler, Faster, Stronger. *arXiv preprint arXiv:2312.10035*.

---

## 9. Appendix A: Forest Biome Presets & Empirical Literature Reference

TLS_to_FDS ships with built-in JSON fuel presets under `presets/` whose defaults are drawn from wildland fuel literature and the FDS User's Guide. All values remain editable directly in the GUI table or by adding custom `.json` preset files.

### 9.1 Built-In Preset Overview

| Biome Preset (`presets/*.json`) | Semantic Layer | Bulk Density ($\text{kg/m}^3$) | Moisture ($M_f$) | $S/V$ ($\text{m}^{-1}$) | Length $L$ ($\text{m}$) | Drag ($C_d$) | Embers |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Ponderosa Pine (Summer)** | Canopy layer | 0.40 | 1.00 (100%) | 3588 | 0.10 | 1.2 | Yes |
| | Surface layer | 0.80 | 0.15 (15%) | 8000 | 0.10 | 1.2 | Yes |
| | Trunks | 10.00 | 1.00 (100%) | 13 | 0.10 | 1.2 | Yes |
| | Litter | 15.00 | 0.05 (5%) | 6000 | 0.10 | 1.2 | Yes |
| **Ponderosa Pine (Winter)** | Canopy layer | 0.40 | 0.90 (90%) | 3588 | 0.10 | 1.2 | Yes |
| | Surface layer | 0.80 | 0.40 (40%) | 8000 | 0.10 | 1.2 | Yes |
| | Trunks | 10.00 | 0.90 (90%) | 13 | 0.10 | 1.2 | Yes |
| | Litter | 15.00 | 0.30 (30%) | 6000 | 0.10 | 1.2 | Yes |
| **Boreal Forest** | Canopy layer | 0.40 | 0.80 (80%) | 3588 | 0.10 | 1.2 | Yes |
| | Surface layer | 0.80 | 0.10 (10%) | 8000 | 0.10 | 1.2 | Yes |
| | Trunks | 10.00 | 0.90 (90%) | 13 | 0.10 | 1.2 | Yes |
| | Litter | 15.00 | 0.05 (5%) | 6000 | 0.10 | 1.2 | Yes |
| **Mediterranean Maritime Pine (*Pinus pinaster*)** | Canopy layer | 0.20 | 1.10 (110%) | 6249 | 0.09 | 1.2 | Yes |
| | Surface layer | 0.70 | 0.20 (20%) | 4850 | 0.006 | 1.2 | Yes |
| | Trunks | 12.00 | 1.00 (100%) | 13 | 0.10 | 1.2 | Yes |
| | Litter | 17.04 | 0.07 (7%) | 4892 | 0.09 | 1.2 | Yes |
| **Mediterranean Aleppo Pine (*Pinus halepensis*)** | Canopy layer | 0.20 | 1.10 (110%) | 4892 | 0.18 | 1.2 | Yes |
| | Surface layer | 0.70 | 0.20 (20%) | 2755 | 0.0035 | 1.2 | Yes |
| | Trunks | 12.00 | 1.00 (100%) | 13 | 0.10 | 1.2 | Yes |
| | Litter | 17.55 | 0.1181 (11.8%) | 6249 | 0.10 | 1.2 | Yes |
| **Blank / Custom (`blank.json`)** | All Layers | `0.0` (*User-Defined*) | `0.0` (*User-Defined*) | `0.0` (*User-Defined*) | `0.0` | `0.0` | *Configurable* |

---

### 9.2 Empirical Bulk Density Literature

Bulk density values ($\text{kg/m}^3$) reported across the wildfire and forestry literature vary substantially between **canopy bulk densities** ($\text{CBD}$) and **ground fuel beds** ($\rho_{\text{litter}}$, $\rho_{\text{duff}}$, $\rho_{\text{moss}}$):

#### 1. Boreal Forest Ecosystems (*Picea mariana*, *Pinus sylvestris*, *Pinus banksiana*)
- *Canopy Bulk Density*: Typically ranges from **$0.15\text{ to }0.50\text{ kg/m}^3$** across circumboreal stands. In dense black spruce (*Picea mariana*) stands, available crown fuel bulk density frequently reaches **$0.40\text{ to }0.70\text{ kg/m}^3$** because of dense, club-like crown tops with semi-serotinous cones (*Alexander et al., 2004; Cruz et al., 2005*). In Scots pine (*Pinus sylvestris*), stands typically exhibit lower mean CBD (**$0.10\text{ to }0.35\text{ kg/m}^3$**).
- *Ground Moss Bed*: Living moss (*Pleurozium schreberi*, *Hylocomium splendens*) has an uncompacted bulk density of **$15.0\text{ to }25.0\text{ kg/m}^3$**, exhibiting high porosity and rapid moisture exchange. Dead/decomposing lower moss layers reach **$30.0\text{ to }60.0\text{ kg/m}^3$** (*Kasischke & Johnstone, 2005*).
- *Boreal Duff Layer*:
  - *Pinus-Picea stands*: BD = **$92.0\text{ kg/m}^3$**, depth = $6.9 \pm 0.12 \text{ cm}$ (Miyanishi & Johnson, 2002).
  - *Picea stands*: BD = **$94.0\text{ kg/m}^3$**, depth = $10.3 \pm 0.11 \text{ cm}$ (Miyanishi & Johnson, 2002).

#### 2. Eucalyptus Plantations (*Eucalyptus globulus*, *E. nitens*)
- *Canopy Bulk Density*: Ranges from **$0.05\text{ to }0.28\text{ kg/m}^3$**. Dense, unthinned young *E. globulus* plantations in Spain and Portugal average **$0.12\text{ to }0.22\text{ kg/m}^3$**, whereas mature or heavily thinned commercial stands exhibit values between **$0.04\text{ and }0.14\text{ kg/m}^3$** (*Fernandes et al., 2009; Gómez-Vázquez et al., 2013*).
- *Litter Layer*: Natural forest floor litter (composed of broad leaves, twigs, and decorticating ribbon bark) exhibits a mean bulk density of **$23.6 \pm 10.6\text{ kg/m}^3$** (ranging between **$18.0\text{ and }35.0\text{ kg/m}^3$**) (*Fernandes et al., 2009*).

#### 3. Mediterranean Pine Ecosystems (*Pinus pinea*, *Pinus pinaster*, *Pinus halepensis*)
- **Stone Pine (*Pinus pinea*)**: Characterized by an umbrella-shaped, spreading crown architecture.
  - *Canopy Bulk Density*: **$0.07\text{ to }0.30\text{ kg/m}^3$** (mean regional inventory values across Spain and Greece cluster around **$0.14\text{ to }0.18\text{ kg/m}^3$**) (*Mitsopoulos & Dimitrakopoulos, 2007; Molina et al., 2019*).
- **Maritime Pine (*Pinus pinaster*)**: High resin content and long, thick needle cast.
  - *Canopy Bulk Density*: **$0.10\text{ to }0.32\text{ kg/m}^3$** (*Álvarez-González et al., 2010; Ruiz-González et al., 2015*).
  - *Litter Layer*: Needle litter beds typically range between **$15.0\text{ and }30.0\text{ kg/m}^3$**.
- **Aleppo Pine (*Pinus halepensis*)**: High canopy flammability with serotinous cone retention.
  - *Canopy Bulk Density*: **$0.09\text{ to }0.22\text{ kg/m}^3$** (*Mitsopoulos & Dimitrakopoulos, 2007*).
  - *Litter Layer*: Needle litter beds typically range between **$15.0\text{ and }28.0\text{ kg/m}^3$**.

---

## 10. Appendix B: Generated Output Files Summary

Upon clicking **Generate FDS Files**, TLS_to_FDS populates the selected output directory with simulation input scripts, binary matrices, rasters, and visual diagnostic tools:

| Output File Name | File Format | Purpose & Compatible Software |
| :--- | :--- | :--- |
| `<sim_name>.fds` | FDS Input Script (`.fds`) | Master simulation file containing mesh, terrain (`&OBST`), wind, ignition, fuel, and diagnostic namelists with Unix line endings. |
| `<layer_name>.bdf` | Fortran Binary Data (`.bdf`) | Vectorized unformatted Fortran sequential binary voxel arrays containing $(X, Y, Z)$ centroids and per-voxel bulk density ($\text{kg/m}^3$). Read directly by FDS. |
| `fds_scene_preview.html` | Interactive 3D HTML Preview | Standalone 3D Plotly pre-simulation domain preview with cubic voxel meshes, bulk-density colormaps, draped ground litter/terrain, wind arrow, and ignition footprint. Openable in any web browser. |
| `run_command.txt` | Plain Text (`.txt`) | Ready-to-copy `fds_local -p <N> -o 1 <sim_name>.fds` execution command matching the configured MPI process count. |
| `litter_bulk_density.tif` | GeoTIFF Raster (`.tif`) | Georeferenced 2D spatial raster grid of ground litter bulk density ($\text{kg/m}^3$). Native drag-and-drop support in QGIS, ArcGIS, GDAL, and Python rasterio. |
| `litter_fuel_load.tif` | GeoTIFF Raster (`.tif`) | Georeferenced 2D spatial raster grid of surface fuel load ($W = \rho_{\text{litter}} \cdot h$, $\text{kg/m}^2$). |
| `litter_bulk_density.png` | Publication PNG Heatmap | High-resolution 2D visual heatmap showing spatial axes in meters, colormap in $\text{kg/m}^3$, statistical metrics box (mean, min, max, std), and tree stem coordinates (in Model 1). |
| `litter_fuel_load.png` | Publication PNG Heatmap | High-resolution 2D visual heatmap showing surface fuel load in $\text{kg/m}^2$. |
| `litter_bulk_density.csv` | Numerical CSV Matrix | Plain-text numerical matrix of 2D bulk density values ($\text{kg/m}^3$) for custom mathematical scripting and spreadsheet analysis. |
| `litter_fuel_load.csv` | Numerical CSV Matrix | Plain-text numerical matrix of 2D surface fuel load values ($\text{kg/m}^2$). |
