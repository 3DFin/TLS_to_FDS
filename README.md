# TLS-to-FDS

[![Python Version](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/)
[![License: GPL-3.0](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![Code Style: Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![FDS Compatibility](https://img.shields.io/badge/FDS-6.8%2B-orange.svg)](https://pages.nist.gov/fds-smv/)
[![GUI](https://img.shields.io/badge/GUI-PySide6%20%2F%20Qt6-brightgreen.svg)](https://doc.qt.io/qtforpython-6/)

**An open-source Python framework and GUI for converting semantically segmented 3D point clouds into Fire Dynamics Simulator (FDS) computational domains.**

---

### Overview
**TLS_to_FDS** converts segmented ground-based 3D point clouds (from Terrestrial Laser Scanning or handheld/mobile LiDAR) into ready-to-run computational domains for the **NIST Fire Dynamics Simulator (FDS)**.

Preparing 3D forest point clouds for FDS usually requires custom scripts and familiarity with both remote-sensing formats and FDS namelist syntax. TLS_to_FDS automates that workflow through a desktop interface: it voxelizes each aerial fuel layer, assigns editable biome fuel properties, builds 2D ground-fuel and terrain surfaces, sets up wind and ignition boundaries, and writes both the `.fds` input script and vectorized Fortran Binary Data (`.bdf`) voxel files.

### Features
* **Cross-Platform Desktop GUI:** Built with PySide6 (Qt6) with tabbed controls for fuel layers, ground fuels, wind and ignition, MPI domain layout, and diagnostic outputs.
* **Two-Stage Dynamic Bulk Density Imputation:** Pre-voxelizes point clouds at 1 cm before aggregating to the FDS grid to reduce scan-overlap and range-attenuation artefacts, while anchoring total fuel mass to a reference resolution (`0.20 m`) and reporting voxel porosity ($\phi$) warnings when porous-media limits are approached.
* **DTM Terrain & 1D Boundary Fuel Model (BFM) Ground Fuels:** Supports Uniform, Tree-Distance Decay (Model 1), and Canopy Turnover with Gaussian Dispersion (Model 2) ground-fuel models compiled into coalesced `&VENT` patches (with automatic `Bare Soil` fallback when litter is disabled). When a DTM is supplied, the pipeline generates coalesced `TERRAIN` `&OBST` blocks and drapes ground fuel and ignition `&VENT`s over the elevation surface.
* **2D Ground Fuel Raster Exports:** Automatically saves GeoTIFF (`.tif`), PNG heatmaps, and CSV matrices for both litter bulk density (kg/m³) and surface fuel load (kg/m²).
* **Interactive 3D Pre-Simulation Preview:** Exports a standalone Plotly 3D HTML scene (`fds_scene_preview.html`) showing voxel bulk densities, draped ground litter/terrain, wind vectors, and ignition footprints before running FDS.
* **Built-In Editable Biome Presets:** Ships with JSON fuel presets (Ponderosa pine, Boreal, Mediterranean Maritime and Aleppo pine, plus a Blank template) using cylindrical drag (`Cd = 1.2`) and editable parameters in the GUI table.
* **FDS Physics & Diagnostics:** Configures multi-mesh MPI partitions, coarse sky meshes, Monin-Obukhov wind profiles (`L`, `Z_0`, `Z_REF`), cell-centered Lagrangian particles (`CELL_CENTERED=.TRUE.`), ember detachment/tracking (`TRACK_EMBERS`), `FIRE ARRIVAL TIME` boundary maps, `NUMBER OF PARTICLES` counters, and RoS tracker lines.
* **Fast C-Accelerated Voxelization:** Uses `dendroptimized` and `numpy` in background `QThread` workers to process millions of points in seconds without freezing the interface.

---

### Installation & Requirements

There are two primary ways to run and deploy **TLS_to_FDS**:

#### 1. Standalone Executable / Application Bundle (Recommended)
You do not need Python installed to run TLS_to_FDS:

* **macOS Application (`TLS_to_FDS.app` / `.dmg`)**:
  1. Download the installer matching your Mac's processor from the [Releases](https://github.com/3DFin/TLS_to_FDS/releases) page or the latest [GitHub Actions](https://github.com/3DFin/TLS_to_FDS/actions) build artifacts:
     * **Apple Silicon (M1 / M2 / M3 / M4)**: Download `TLS_to_FDS_macOS_AppleSilicon.dmg` (or `.zip`).
     * **Intel Mac (Core i5 / i7 / i9 / Xeon)**: Download `TLS_to_FDS_macOS_Intel.dmg` (or `.zip`).
  2. Open the `.dmg` and drag **TLS_to_FDS** into your **Applications** folder (or extract the `.zip`).
  3. **macOS Gatekeeper / Compatibility Note**:
     * Open-source scientific binaries are not signed with a paid Apple Developer certificate.
     * If macOS prevents opening the application with a message such as *"Apple could not verify TLS_to_FDS"*, simply open Terminal and run:
       ```bash
       xattr -cr /Applications/TLS_to_FDS.app
       ```
       *(This removes the macOS quarantine attribute and allows the app to launch normally).*
* **Windows Application (`TLS_to_FDS.exe`)**:
  Download `TLS_to_FDS_Windows.zip` from [Releases](https://github.com/3DFin/TLS_to_FDS/releases), extract the archive, and double-click `TLS_to_FDS.exe`.
* **Linux Standalone**:
  Download `TLS_to_FDS_Linux.tar.gz`, extract the archive, and run `./TLS_to_FDS`.

---

#### 2. Compiling Standalone Packages from Source

You can build native standalone binaries on your own computer:

* **Building on macOS (Apple Silicon M-Series or Intel)**:
  1. Clone repository and install Python 3.10+:
     ```bash
     git clone https://github.com/3DFin/TLS_to_FDS.git
     cd TLS_to_FDS
     python3 -m venv .venv
     source .venv/bin/activate
     pip install -e .
     ```
  2. Run the automated build script:
     ```bash
     python build_exe.py
     ```
  3. The build process automatically detects your CPU architecture and outputs:
     * `dist/TLS_to_FDS.app` (Native macOS Application Bundle with embedded presets)
     * `dist/TLS_to_FDS_macOS_AppleSilicon.dmg` or `dist/TLS_to_FDS_macOS_Intel.dmg` (Drag-and-drop Disk Image installer)
     * `dist/TLS_to_FDS_macOS_AppleSilicon.zip` or `dist/TLS_to_FDS_macOS_Intel.zip` (Portable Zip Archive)

* **Building on Windows**:
  ```powershell
  python -m venv .venv
  .venv\Scripts\activate
  pip install -e .
  python build_exe.py
  ```
  Generates `dist/TLS_to_FDS/TLS_to_FDS.exe`.

* **Building on Linux**:
  ```bash
  sudo apt-get update && sudo apt-get install -y libegl1 libgl1 libxkbcommon-x11-0
  pip install -e .
  python build_exe.py
  ```

---

#### 3. Python Development Environment (For Contributors)
If you wish to modify the source code or run the application from source:

1. Clone this repository:
    ```bash
    git clone https://github.com/3DFin/TLS_to_FDS.git
    cd TLS_to_FDS
    ```
2. Ensure you have Python 3.10+ installed (Python 3.9+ is supported, CI tests 3.10–3.13).
3. Create and activate a virtual environment.
4. Install the package in editable mode with development dependencies:
    ```bash
    pip install -e .[dev]
    ```
5. Launch the application via the registered CLI command:
    ```bash
    tls-to-fds
    ```
*(Note: The CI pipeline automatically enforces `ruff` styling and runs `pytest` on all pull requests.)*

---

## Quick Start Guide

### Step 1: Obtain Test Data
You can download a testing dataset from the UKCEH Environmental Information Data Centre:

Download Link: [UKCEH Catalogue - Wildfire Fuel Test Data](https://catalogue.ceh.ac.uk/documents/467a735f-b03c-4c30-8781-82f0e11aec28)

This dataset includes five segmented point clouds in LAS format, representing different fuel classes from a forest plot. The forest plot consists of a 40 x 40 m Pinus ponderosa plot scanned with a Riegl-VZ400i in Sycan Marsh, Oregon, USA. 

* `grass_crop.las`: 3D point cloud storing the fuel class "grass" present in the forest plot.
* `shrub_crop.las`: 3D point cloud storing the fuel class "shrub" present in the forest plot.
* `wood_crop.las`: 3D point cloud storing the fuel class "tree stem" present in the forest plot.
* `leaf_crop.las`: 3D point cloud storing the fuel class "tree branch+leaves" present in the forest plot.
* `leaf_crop_high.las`: 3D point cloud storing the fuel class "tree branch+leaves" after applying a virtual treatment (pruning branches below 3 m).

---

## Planned Updates

* **Adaptive Bulk Density Clamping:** Replacing fixed $[0.05\times, 4.0\times]$ dynamic bulk-density bounds with data-driven quantile/MAD limits and physical packing-ratio caps tailored to each forest stand.
* **Vertical Mesh Stretching (`&TRNZ`) & Flexible Ignition:** Optional vertically stretched single-tier meshes for better MPI load balancing, plus free-positioned ignition lines and optional `SPREAD_RATE`.
* **In-App 3D Scene Preview & Segmentation:** Embedding `fds_scene_preview.html` directly inside the GUI and integrating automated point-cloud segmentation (3DFoS / Point Transformer V3).
* **Expanded Biome Presets:** Adding presets for Mediterranean shrublands, eucalypt plantations, and longleaf pine stands.

---

## Acknowledgments & Funding
This work was supported by the **UK NERC project** (NE/T001194/1): *‘Advancing 3D Fuel Mapping for Wildfire Behaviour and Risk Mitigation Modelling’*, the **Spanish Knowledge Generation project** (PID2021-126790NB-I00): *‘Advancing carbon emission estimations from wildfires applying artificial intelligence to 3D terrestrial point clouds’* and **FSE+**, research grant *‘FIREPROs’* (IDE/2024/000780) funded by the **Principality of Asturias Government (Spain)**.
