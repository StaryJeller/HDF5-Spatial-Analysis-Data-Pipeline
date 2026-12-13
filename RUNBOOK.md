# Grading and operation runbook

This guide uses Windows PowerShell from the repository root. The test suite
can run without the experimental data; the processing walkthrough requires
data supplied separately by the project owner. Generated outputs can be large.

## 1. Set up and test

Install Python 3.11 or newer, then:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
python -m ruff check .
python -m pytest -q
```

Replace `py -3.14` with another installed Python version of at least 3.11 if
needed. Use the same activated environment for all commands. If PowerShell
activation is unavailable, invoke `.\.venv\Scripts\python.exe` instead of
`python`.

The tests create temporary synthetic data, including an end-to-end
multi-quadrant run; they do not require the raw scans or QGIS. Passing tests
demonstrates software behavior, not scientific validation of an acquisition.

## 2. Prepare overview data

Raw scans are intentionally excluded from Git. Obtain them separately and put
two or more quadrant directories under `Playtest_model\Testmodel_4_quadrant`:

```text
Testmodel_4_quadrant\
  190607_NCoT_19_SW\
    NCoT_19_SW_2026-05-08_190607_0.00eV.h5
    sdd1_0.bin
    sdd2_0.bin
    sdd3_0.bin
    sdd4_0.bin
  192137_NCoT_19_SE\
    NCoT_19_SE_2026-05-08_192137_0.00eV.h5
    sdd1_0.bin ... sdd4_0.bin
  193707_NCoT_19_NE\
    NCoT_19_NE_2026-05-08_193707_0.00eV.h5
    sdd1_0.bin ... sdd4_0.bin
  195237_NCoT_19_NW\
    NCoT_19_NW_2026-05-08_195237_0.00eV.h5
    sdd1_0.bin ... sdd4_0.bin
```

These names match the local **NCoT_19 overview** playtest acquisitions. The
files are not tracked in Git, so a separate checkout must be populated with
the raw files before running the examples. The software accepts two or more
compatible quadrants.

Each quadrant must have exactly one `.h5` file, the same four detector
filenames, and compatible local X/Y grids. The HDF5 datasets
`/hexapod_waves/x` and `/hexapod_waves/y` must match the chronological
detector observations. Each binary is little-endian unsigned 32-bit with
256 values per observation. An MCC flyer CSV is optional for the overview.
Other detector counts can be selected explicitly with `--expected-detectors`;
every quadrant must still contain the same detector files.

## 3. Process and inspect the overview

```powershell
python -m transform_pipeline.quadrant_cli `
    "Playtest_model\Testmodel_4_quadrant" `
    --no-save-cubes --no-comparison
```

The command processes each detector and writes:

```text
<quadrant>\prototype_output\
  canonical_sgm.zarr\
  canonical_dataset_summary.json
  detector_manifest.json
  detectors\  combined\  detector_shifts\
stitched_output\
  mosaic.zarr\
  mosaic_preview.png
  mosaic_stitch_manifest.json
  quadrant_pipeline_manifest.json
```

Check `mosaic_preview.png` visually and inspect the manifests and shift tables.
The stitch manifest records per-tile snap residuals and fractions; the default
nearest-cell placement allows up to half a grid cell plus the coordinate
tolerance. This is placement on a common grid, **not** image registration
between quadrants.

On the inspected NCoT_19 data, the NE and NW tiles have Y snap residuals of
approximately 0.455 grid cells. Check whether that displacement is acceptable
before interpreting the mosaic spatially. Mosaics created by older code may
also label every source tile `prototype_output`; regenerate them to record
the quadrant directory names.

```powershell
python -c "import xarray as xr; p=r'Playtest_model\Testmodel_4_quadrant\stitched_output\mosaic.zarr'; ds=xr.open_zarr(p, consolidated=True, chunks=None); print('dimensions:', dict(ds.sizes)); print('variables:', list(ds.data_vars)); ds.close()"
```

The quantitative mosaic is Zarr; the PNG is only a display preview. The
`--no-save-cubes` example omits spectral cubes. To create a spectral mosaic,
omit `--no-save-cubes` and add `--include-spectral-stitch`; this uses
substantially more disk space.

The command refuses to reuse existing quadrant outputs or a run manifest
without `--overwrite`. For a rerun, preserve any needed results first, then
append `--overwrite`. It updates generated products, not raw scan files.
Optional files from older runs may remain on disk, but the canonical dataset
uses the current run's manifest. For an unambiguous handoff, use a fresh copy
of the input directories. If a previous run failed, inspect its partial
outputs before rerunning.

## 4. Optional: one scan

Place the files described in
[Playtest_model/Testmodel_1_quadrant/README.md](Playtest_model/Testmodel_1_quadrant/README.md),
then run. The local playtest inspected for this guide contains
`NCo_7_SW_2026-05-09_150721_0.00eV.h5`, a different sample from the
NCoT_19 four-quadrant overview. A different acquisition can be supplied here
instead.

```powershell
python -m transform_pipeline.cli `
    "Playtest_model\Testmodel_1_quadrant" `
    --all-detectors --output-dir "processed_output\one_quadrant"
```

This produces per-detector and combined TIFF/NumPy products, not a mosaic.
Choose a fresh output directory to avoid mixing outputs from different runs.

## 5. Optional: energy stack and GeoTIFFs

The fine-stack input root needs exactly one `*_stack_data.h5` file and an
energy-named directory for each acquisition. Each energy directory needs one
`mcc_flyer_*.csv` and four equally sized SDD binaries. See
`python -m transform_pipeline.xanes_cli --help` for energy selection options.

The local raw fine-stack playtest is **NCoT_19_SE_pt1**, under
`Playtest_model\Testmodel_finestack\213657_NCoT_19_SE_pt1_carbon_k_stack`.
It contains 168 energy directories named from 270 to 320 eV and one
`2026-05-08_213706_stack_data.h5` file. It is an SE ROI of the NCoT_19
sample named by the overview; this does not establish a validated spatial
transformation between the products. The stack and raw data are not tracked
in Git.

The local `Testmodel_finestack` also has `203646_NCoT_19_SW_pt1_carbon_k_stack`,
`210533_NCoT_19_SW_pt2_carbon_k_stack`, and
`220550_NCoT_19_NE_pt1_carbon_k_stack` directories. At inspection these
contained processed output only, not the raw stack inputs required below.

```powershell
python -m transform_pipeline.xanes_cli `
    "Playtest_model\Testmodel_finestack\213657_NCoT_19_SE_pt1_carbon_k_stack"
python -m transform_pipeline.xanes_diagnostics_cli `
    "Playtest_model\Testmodel_finestack\213657_NCoT_19_SE_pt1_carbon_k_stack\processed_output\canonical_xanes_stack.zarr"
```

The stack's incident-energy values are parsed from folder names, such as
`NCoT_19_SE_pt1_carbon_k_270_00eV`; they are not read from the HDF5 energy
array by the processing command. Compare them with acquisition metadata before
interpreting the spectrum. Detector-channel indices are a separate,
uncalibrated axis.

The optional acquisition-metadata inventory pairs HDF5 array positions with
zero-based flyer filename indexes. This is an assumption, not a confirmed
property of every acquisition; verify it against the source records. For the
local NCoT_19 SE pt1 stack, the indexed HDF5 energy values match all 168
folder-derived energies.

The stack is written under `processed_output`, alongside a manifest and
detector shift tables. `--resume` checks the combination mode and fingerprints
of source paths, sizes, and modification times before skipping completed
energies; it requires those previously selected energies to remain in the
selection. Fingerprints are not content hashes. Older stores without them
must be rebuilt rather than resumed. `--overwrite` rebuilds the output; do not
combine it with `--resume`. Each stack output needs its own parent directory:
its shift tables and manifest use fixed names alongside the Zarr store.

With both an overview and a fine stack available, export them together:

```powershell
python -m transform_pipeline.geotiff_export_cli `
    "Playtest_model\Testmodel_4_quadrant\stitched_output\mosaic.zarr" `
    "Playtest_model\Testmodel_finestack\213657_NCoT_19_SE_pt1_carbon_k_stack\processed_output\canonical_xanes_stack.zarr" `
    --overview-id "NCoT_19" --fine-stack-id "NCoT_19_SE_pt1"
```

These identifiers are written into the output metadata. Substitute the actual
sample and ROI identifiers if using different acquisitions.

The command writes `mosaic_intensity_georeferenced.tif` and
`sdd3_integrated_counts_by_energy_georeferenced.tif` beside their source
stores. Use `--overview-spectrum-store` to additionally export a spectral
overview mosaic. `--overview-incident-energy-ev` records a known,
operator-supplied setpoint; it does not calibrate detector channels. Existing
TIFFs are replaced only with `--overwrite`. See the command's `--help` for
destination options.

The exporter **assumes**, but does not check or convert, input X/Y units to
millimeters. Confirm the acquisition units before export. Its sample-specific
CRS is a synthetic projected compatibility CRS, not a geodetic reference or
a true engineering CRS; do not reproject it as though it described Earth
coordinates. Do not assume spatial alignment, even for the same sample,
without a validated transform.
Fine-stack bands are folder-derived incident energies; overview spectral
bands are uncalibrated detector channels. Values have been registered and may be
combined or averaged; they are not untouched raw counts or validated
I0-normalized products.

## 6. Optional: inspect spectra in QGIS

Copy the `qgis_plugins\xanes_spectral_inspector` folder into the active QGIS
profile's `python\plugins` directory, restart QGIS, and enable **SGM XANES
Spectral Inspector** under Plugins. Add a spectral GeoTIFF, open **Raster >
XANES Spectral Inspector**, select the layer, and use **Click map to sample
pixel**. The interval controls highlight a plot range; they do not generate a
channel-range map. The plugin does not change the source raster.

## Troubleshooting

- **Missing raw files:** populate the layout in section 2 or provide your own
  scan root. The repository does not include acquisitions.
- **Existing output:** choose a fresh input/output location, or back up derived
  products and explicitly use `--overwrite` where supported.
- **Missing import:** activate the environment and rerun
  `python -m pip install -e ".[test]"` with that environment's interpreter.
- **Unexpected detector or geometry error:** check matching detector filenames,
  binary sizes, HDF5 pairing, scan geometry, and input units before proceeding.
