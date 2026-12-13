# HDF5-to-GeoTIFF Spatial Data Pipeline

This project reconstructs Canadian Light Source SGM fly scans from HDF5 stage
coordinates and SDD detector binaries. It corrects serpentine scan order,
registers detector rows, stitches quadrant scans, and exports spatial and
incident-energy data for inspection in QGIS. The goal is to turn separate
acquisition files into inspectable spatial products for exploring detector
signals across a sample.

## Setup

Install Python 3.11 or newer. From the repository root in Windows PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[test]"
python -m ruff check .
python -m pytest -q
```

The tests use synthetic data, so they can run before the playtest files are
available. Use the same environment for the commands below.

If GNU Make is available, the equivalent review workflow is `make help`,
`make init`, `make check`, and `make docs`. Run it in an activated Python
environment; `make init` installs the project, test tools, and API
documentation generator. `make docs` writes HTML to `docs/`. Without Make,
the PowerShell commands above provide the same installation and checks; run
the following to build the same API documentation. This Python workflow also
works on Windows without requiring Conda or Make.

```powershell
python -m pip install -e ".[docs]"
python -m pdoc -o docs transform_pipeline.pipeline transform_pipeline.quadrant_pipeline `
    transform_pipeline.io.readers.cls_sgm transform_pipeline.stitching.coordinate `
    transform_pipeline.stitching.mosaic transform_pipeline.xanes.discovery `
    transform_pipeline.xanes.processing transform_pipeline.gis_export.geotiff_products
```

## Input data

Raw acquisitions are supplied separately and are not tracked in Git. Place
the playtest files under `Playtest_model`:

```text
Playtest_model\
  Testmodel_1_quadrant\
    NCo_7_SW_2026-05-09_150721_0.00eV.h5
    sdd1_0.bin ... sdd4_0.bin
  Testmodel_4_quadrant\
    190607_NCoT_19_SW\
    192137_NCoT_19_SE\
    193707_NCoT_19_NE\
    195237_NCoT_19_NW\
  Testmodel_finestack\
    213657_NCoT_19_SE_pt1_carbon_k_stack\
      2026-05-08_213706_stack_data.h5
      NCoT_19_SE_pt1_carbon_k_270_00eV\
      ...
```

Each overview quadrant contains one `.h5` file and four `sdd*_0.bin` files.
Each fine-stack energy directory contains one `mcc_flyer_*.csv` file and four
detector binaries. The single-scan NCo_7 input is separate from the NCoT_19
overview and fine stack.

## Run the pipeline

### Single scan

Reconstruct and combine all detectors in one scan:

```powershell
python -m transform_pipeline.cli `
    "Playtest_model\Testmodel_1_quadrant" `
    --all-detectors --output-dir "processed_output\one_quadrant"
```

The output directory contains per-detector and combined TIFF/NumPy images,
validity masks, and row-shift tables. Choose a fresh output directory for
another run.

### Four-quadrant overview

Process each quadrant and stitch their registered counts into a mosaic:

```powershell
python -m transform_pipeline.quadrant_cli `
    "Playtest_model\Testmodel_4_quadrant" `
    --no-save-cubes --no-comparison
```

Each quadrant receives a `prototype_output\canonical_sgm.zarr` dataset. The
overview is written to `stitched_output\mosaic.zarr`, with a PNG preview and
stitch and pipeline manifests. The flags omit large spectral cubes and
comparison images. To include a spectral mosaic, omit `--no-save-cubes` and
add `--include-spectral-stitch`.

### Fine-energy stack

Process the NCoT_19 SE pt1 energy stack and create diagnostic plots:

```powershell
python -m transform_pipeline.xanes_cli `
    "Playtest_model\Testmodel_finestack\213657_NCoT_19_SE_pt1_carbon_k_stack"
python -m transform_pipeline.xanes_diagnostics_cli `
    "Playtest_model\Testmodel_finestack\213657_NCoT_19_SE_pt1_carbon_k_stack\processed_output\canonical_xanes_stack.zarr"
```

The stack command writes `processed_output\canonical_xanes_stack.zarr`, a
manifest, and detector shift tables. Diagnostics are written under
`processed_output\diagnostics`. Use `--max-energies 2` on the stack command
for a shorter run, or `--resume` to continue a compatible existing run. Give
each stack output its own parent directory for its manifest and shift tables.

### GeoTIFF export

After processing the overview and fine stack, export both:

```powershell
python -m transform_pipeline.geotiff_export_cli `
    "Playtest_model\Testmodel_4_quadrant\stitched_output\mosaic.zarr" `
    "Playtest_model\Testmodel_finestack\213657_NCoT_19_SE_pt1_carbon_k_stack\processed_output\canonical_xanes_stack.zarr" `
    --overview-id "NCoT_19" --fine-stack-id "NCoT_19_SE_pt1"
```

The command writes `mosaic_intensity_georeferenced.tif` and
`sdd3_integrated_counts_by_energy_georeferenced.tif` beside their source
stores. The IDs are recorded in the TIFF metadata; change them when using
different samples. The quadrant, stack, and export commands accept
`--overwrite` when intentionally replacing existing results.

For options on any command, append `--help`. A step-by-step grading walkthrough
is also available in [RUNBOOK.md](RUNBOOK.md).

## Evaluation

The test suite checks reconstruction, registration, stitching, metadata, and
GeoTIFF export. To run just the data-free, end-to-end overview example:

```powershell
python -m pytest -q tests\test_synthetic_workflow.py
```

It creates two synthetic quadrant scans and checks that the command produces
a 4-by-79-pixel mosaic with finite values. For the inspected local playtest,
the four NCoT_19 quadrants were also processed into a 546-by-562-pixel mosaic;
two SE pt1 energies (270 and 271 eV) were processed, resumed, and exported
alongside the overview.

## Inspect spectra in QGIS

Copy `qgis_plugins\xanes_spectral_inspector` into the active QGIS profile's
`python\plugins` directory. Restart QGIS, enable **SGM XANES Spectral
Inspector**, and add a spectral GeoTIFF. Open **Raster > XANES Spectral
Inspector**, select the layer, and choose **Click map to sample pixel**.

## Interpreting results

Outputs are registered detector counts, not concentrations or validated
oxidation states; detector channels are uncalibrated, and fine-stack energies
come from directory names. I0 correction, background subtraction, and final
XANES normalization are not validated. GeoTIFF export assumes millimeter input
coordinates and uses a synthetic projected CRS; verify units and spatial
alignment before comparing products. The inspected NCoT_19 northern quadrants
snap by approximately 0.455 grid cells in Y. Next steps are to validate
spatial alignment and scientific corrections against acquisition records; the
complete 168-energy stack and QGIS interaction remain unverified in the
evaluation described above.

## Repository contents

| Path | Purpose |
| --- | --- |
| `transform_pipeline/` | Readers, reconstruction, registration, stitching, XANES, and GIS export |
| `Playtest_model/` | Playtest input locations and layout descriptions |
| `tests/` | Unit and synthetic integration tests |
| `qgis_plugins/` | QGIS spectral inspector |
| `development/diagnostics/` | Exploratory diagnostic scripts |
| `paper/` | Project writing materials |
| `RUNBOOK.md` | Detailed grading and operation walkthrough |
