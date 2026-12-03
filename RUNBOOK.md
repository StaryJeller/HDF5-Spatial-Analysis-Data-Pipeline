# Reproducible overview runbook

This runbook takes a new operator from environment setup to a stitched,
four-quadrant overview output. It describes the currently runnable pipeline;
it does not claim that the output is a calibrated GeoTIFF or a normalized
XANES product.

## What this procedure produces

For each quadrant, the pipeline reconstructs the serpentine detector rasters,
registers each detector independently, optionally combines detector counts,
and writes a canonical Zarr dataset. It then stitches those quadrant stores by
their recorded X/Y coordinates.

The principal outputs are:

```text
Testmodel_4_quadrant/
├── <quadrant>/prototype_output/
│   ├── canonical_sgm.zarr/
│   ├── canonical_dataset_summary.json
│   ├── detector_manifest.json
│   ├── detectors/
│   ├── combined/
│   └── detector_shifts/
└── stitched_output/
    ├── mosaic.zarr/
    ├── mosaic_preview.png
    ├── mosaic_stitch_manifest.json
    └── quadrant_pipeline_manifest.json
```

`mosaic.zarr` is the quantitative, coordinate-indexed overview. The PNG is a
display preview. Neither is a QGIS GeoTIFF. The TIFFs under `prototype_output`
are useful raster exports, but currently do not contain validated GeoTIFF
georeferencing.

## 1. Prepare the input data

Raw scan data are intentionally excluded from Git. Obtain the data separately
and place it under `Playtest_model\Testmodel_4_quadrant` (or use another root).
Each immediate child quadrant directory must contain exactly one `.h5` file and
the four detector files:

```text
one_quadrant_directory/
├── scan.h5
├── sdd1_0.bin
├── sdd2_0.bin
├── sdd3_0.bin
├── sdd4_0.bin
└── mcc_flyer_0.csv    # optional; not used by the mosaic command
```

The HDF5 must provide the scan coordinates at `/hexapod_waves/x` and
`/hexapod_waves/y`. The detector binaries are expected to contain little-endian
unsigned 32-bit values with 256 channels per spatial observation. See
`Playtest_model\Testmodel_4_quadrant\README.md` for the directory contract.

The included local playtest data, when available, has these four directories:

```text
150721_NCo_7_SW
152250_NCo_7_SE
153821_NCo_7_NE
155353_NCo_7_NW
```

## 2. Create and install the environment

Use Python 3.11 or newer. From the repository root in PowerShell:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
```

The `pyproject.toml` runtime dependencies include the packages needed for
multi-quadrant Zarr writing (`xarray` and Zarr). Use the same activated
environment for the tests and processing commands.

Check that the environment imports the package and can see the data:

```powershell
python -c "import transform_pipeline; print(transform_pipeline.__file__)"
Test-Path "Playtest_model\Testmodel_4_quadrant"
```

The import path should point into this checkout, and `Test-Path` should print
`True`.

## 3. Run the tests

```powershell
python -m pytest -q
```

Do not continue if this reports failures. The tests validate code behavior;
they do not replace validation of a new scan's HDF5/binary pairing or scientific
interpretation.

## 4. Process and stitch the quadrants

For the included four-quadrant layout:

```powershell
python -m transform_pipeline.quadrant_cli `
    "Playtest_model\Testmodel_4_quadrant" `
    --no-save-cubes `
    --no-comparison
```

The command discovers the processable immediate child directories, processes
all four SDD detectors in each, and creates the coordinate mosaic. It will stop
if a previous `quadrant_pipeline_manifest.json` already exists. To deliberately
rerun and replace generated outputs, add `--overwrite`:

```powershell
python -m transform_pipeline.quadrant_cli `
    "Playtest_model\Testmodel_4_quadrant" `
    --no-save-cubes `
    --no-comparison `
    --overwrite
```

`--overwrite` replaces derived outputs under each quadrant's `prototype_output`
and the root `stitched_output`; it does not modify the source HDF5, SDD, or CSV
files. Keep a backup of any generated products you need before using it.

For another input root, substitute its path:

```powershell
python -m transform_pipeline.quadrant_cli `
    "D:\data\sample_id\quadrants" `
    --no-save-cubes `
    --no-comparison
```

The four scans must already share compatible local X/Y coordinate conventions.
The stitcher uses those coordinates; it does not infer a sample boundary,
perform a sample-to-ROI transform, or combine different samples.

## 5. Verify the output

The command prints the mosaic store and preview paths. Confirm that these files
exist:

```powershell
Test-Path "Playtest_model\Testmodel_4_quadrant\stitched_output\mosaic.zarr\.zmetadata"
Test-Path "Playtest_model\Testmodel_4_quadrant\stitched_output\mosaic_preview.png"
Test-Path "Playtest_model\Testmodel_4_quadrant\stitched_output\mosaic_stitch_manifest.json"
```

Open the preview:

```powershell
Invoke-Item "Playtest_model\Testmodel_4_quadrant\stitched_output\mosaic_preview.png"
```

Open the quantitative Zarr and report its dimensions and variables:

```powershell
python -c "import xarray as xr; p=r'Playtest_model\Testmodel_4_quadrant\stitched_output\mosaic.zarr'; ds=xr.open_zarr(p, consolidated=True); print('dimensions:', dict(ds.sizes)); print('variables:', list(ds.data_vars)); ds.close()"
```

For the currently validated local playtest output, the mosaic dimensions are
`y=546`, `x=562`, and `channel=256`. The exact shape can differ for other
acquisitions. Review `quadrant_pipeline_manifest.json` and
`mosaic_stitch_manifest.json` for source paths, coordinate bounds, overlap
policy, and the output dimensions.

## 6. Optional: process one scan without stitching

To process one scan using all four detectors, with output directed away from
the source directory:

```powershell
python -m transform_pipeline.cli `
    "Playtest_model\Testmodel_1_quadrant" `
    --all-detectors `
    --output-dir "processed_output\one_quadrant_demo"
```

This produces per-detector and combined TIFF/NumPy files and a detector
manifest. It is a single-scan reconstruction, not a four-quadrant mosaic.

## Current scientific and interoperability limits

- The overview pipeline preserves raw detector-channel counts; it does not
  perform validated incident-flux (`I0`) normalization.
- Ring current has not been established as a valid `I0` proxy. Do not use the
  provisional normalization output as a final scientific XANES product.
- A quadrant acquired at one incident energy cannot provide a pixel-wise
  XANES spectrum.
- The standalone GeoTIFF procedure below exports the overview intensity map
  and the fine-stack energy cube with affine transforms and sample-specific
  local CRS metadata. The files are verified with Rasterio/GDAL; they have not
  yet been visually inspected in the QGIS desktop canvas. Both files have
  loaded and returned raster values through the QGIS 3.44 raster-layer API.
- GeoPackage/vector layers and overview-to-ROI coordinate linkage remain
  experimental and are not created by this runbook.
- Fine-stack ROI-to-overview coordinates and sample geometry must be supplied
  and validated before making linked spatial layers or cross-sample claims.

## Troubleshooting

**`FileNotFoundError` for a playtest folder:** the raw data are not included in
Git. Populate the directory using the input contract above or provide the
correct root path.

**`FileExistsError` for `quadrant_pipeline_manifest.json`:** the output root
already contains results. Use a fresh copy/output root for a clean run, or use
`--overwrite` only when replacing those derived products is intended.

**Unexpected quadrant count:** the root must contain at least two immediate
child directories, each with exactly one `.h5` file and matching SDD files.

**Zarr or xarray import error:** activate the project virtual environment and
run `python -m pip install -e ".[test]"` again in that same environment.

## Fine-scale energy-stack procedure

The fine-stack workflow is separate from the single-energy quadrant overview.
It registers every detector at every incident energy and preserves the
uncalibrated 256-channel pulse-height axis. The current local example is:

```text
Playtest_model\Testmodel_finestack\
└── 025057_NCoT_2_SE_pt1_carbon_k_stack\
    ├── 2026-05-09_025107_stack_data.h5
    ├── NCoT_2_SE_pt1_carbon_k_270_00eV\
    │   ├── mcc_flyer_0.csv
    │   ├── sdd1_0.bin ... sdd4_0.bin
    │   └── ...
    └── ... one directory per energy ...
```

The stack root must contain one `*_stack_data.h5` file and one energy-named
directory per acquisition. Each energy directory must have one
`mcc_flyer_*.csv` and exactly four equally sized SDD binaries.

### 1. Process the registered energy stack

For a fresh input directory with no prior output:

```powershell
python -m transform_pipeline.xanes_cli `
    "Playtest_model\Testmodel_finestack\025057_NCoT_2_SE_pt1_carbon_k_stack"
```

This processes all discovered energies and writes:

```text
processed_output\
├── canonical_xanes_stack.zarr\
├── xanes_stack_manifest.json
└── energy_detector_shifts\
```

For the already-processed local example, use `--resume`; completed energies
are skipped rather than recomputed:

```powershell
python -m transform_pipeline.xanes_cli `
    "Playtest_model\Testmodel_finestack\025057_NCoT_2_SE_pt1_carbon_k_stack" `
    --resume
```

Use `--overwrite` only to deliberately rebuild the output Zarr store from
scratch. Do not combine `--resume` and `--overwrite`.

### 2. Verify the stack

```powershell
python -c "import xarray as xr; p=r'Playtest_model\Testmodel_finestack\025057_NCoT_2_SE_pt1_carbon_k_stack\processed_output\canonical_xanes_stack.zarr'; ds=xr.open_zarr(p, consolidated=True); print('dimensions:', dict(ds.sizes)); print('energies:', float(ds.incident_energy.min()), 'to', float(ds.incident_energy.max()), 'eV'); ds.close()"
```

The local example contains 168 energies from 270 to 320 eV, four detectors,
24×24 spatial pixels, and 256 detector channels.

### 3. Generate previews and registration diagnostics

```powershell
python -m transform_pipeline.xanes_diagnostics_cli `
    "Playtest_model\Testmodel_finestack\025057_NCoT_2_SE_pt1_carbon_k_stack\processed_output\canonical_xanes_stack.zarr"
```

The command reads the shift tables beside the store and writes reports to
`processed_output\diagnostics\`, including:

- `registered_energy_contact_sheet.png`: five sampled energy maps; each
  24×24 panel is enlarged 10× with nearest-neighbor scaling;
- `aggregate_detector_spectra.png` and `.csv`;
- `xanes_registration_quality.csv` and `.json`.

Open the image with:

```powershell
Invoke-Item "Playtest_model\Testmodel_finestack\025057_NCoT_2_SE_pt1_carbon_k_stack\processed_output\diagnostics\registered_energy_contact_sheet.png"
```

By default, rerunning diagnostics rewrites those report files. To preserve the
existing reports, select a new destination with `--output-directory`.

These are inspection products, not final spectral normalization. Map panels
are independently percentile-scaled for visibility; do not compare their
brightness as absolute counts. This procedure does not apply validated I0
correction, calibrated SDD channels, energy-reference alignment, or final
pre-edge/post-edge normalization. Keep raw and diagnostic outputs separate
from any later scientifically accepted product.

## Export the overview and fine stack to GeoTIFF

The export command reads the stitched overview Zarr and the canonical
fine-stack Zarr. It preserves the samples separately:

- the overview TIFF is one band of stitched registered total counts;
- an optional spectral overview TIFF has one band per SDD detector channel;
- the fine-stack TIFF is a 168-band raster, one SDD3 full-channel integrated
  count image per incident energy, with energy recorded in each band
  description and tag;
- invalid pixels are written as nodata (`-9999`);
- each TIFF receives a sample-specific local CRS and an affine transform from
  its X/Y pixel-center coordinates. The CRS is a sample-local engineering
  coordinate system in millimeters, with no Earth/geodetic tie.

The existing `mosaic.zarr` and `mosaic_intensity_georeferenced.tif` contain
total counts only. To preserve the full per-pixel detector spectrum, create a
separate spectral mosaic from the four canonical quadrant stores:

```powershell
python -m transform_pipeline.stitching_cli `
    "Playtest_model\Testmodel_4_quadrant\150721_NCo_7_SW\prototype_output\canonical_sgm.zarr" `
    "Playtest_model\Testmodel_4_quadrant\152250_NCo_7_SE\prototype_output\canonical_sgm.zarr" `
    "Playtest_model\Testmodel_4_quadrant\153821_NCo_7_NE\prototype_output\canonical_sgm.zarr" `
    "Playtest_model\Testmodel_4_quadrant\155353_NCo_7_NW\prototype_output\canonical_sgm.zarr" `
    --output "Playtest_model\Testmodel_4_quadrant\stitched_output\mosaic_spectral.zarr" `
    --include-spectral `
    --verify-roundtrip
```

This writes `mosaic_counts_registered` with all 256 detector channels per
pixel. Its channel axis is not calibrated to eV; the values are raw channel
counts, combined across detectors by the canonical processing step and
coordinate-stitched with the selected overlap policy.

For the local playtest products:

```powershell
python -m transform_pipeline.geotiff_export_cli `
    "Playtest_model\Testmodel_4_quadrant\stitched_output\mosaic.zarr" `
    "Playtest_model\Testmodel_finestack\025057_NCoT_2_SE_pt1_carbon_k_stack\processed_output\canonical_xanes_stack.zarr" `
    --overview-id "NCo_7" `
    --fine-stack-id "NCoT_2_SE_pt1" `
    --overview-spectrum-store "Playtest_model\Testmodel_4_quadrant\stitched_output\mosaic_spectral.zarr" `
    --overview-incident-energy-ev 600
```

The playtest overview's 600 eV setpoint was supplied by the operator because it
is absent from the source HDF5 metadata. The export records that provenance in
the TIFF tags. Only supply this option when the acquisition setpoint is known.
For the spectral TIFF it is stored as acquisition context; the actual band
axis remains detector channel. It does not convert channels to eV or normalize
the counts.

By default, the TIFFs are written beside their source stores:

```text
Testmodel_4_quadrant\stitched_output\mosaic_intensity_georeferenced.tif
Testmodel_4_quadrant\stitched_output\mosaic_spectral_channels_georeferenced.tif
025057_NCoT_2_SE_pt1_carbon_k_stack\processed_output\
    sdd3_integrated_counts_by_energy_georeferenced.tif
```

Verify the files with Rasterio/GDAL:

```powershell
@'
import rasterio

paths = [
    r"Playtest_model\Testmodel_4_quadrant\stitched_output\mosaic_intensity_georeferenced.tif",
    r"Playtest_model\Testmodel_4_quadrant\stitched_output\mosaic_spectral_channels_georeferenced.tif",
    r"Playtest_model\Testmodel_finestack\025057_NCoT_2_SE_pt1_carbon_k_stack\processed_output\sdd3_integrated_counts_by_energy_georeferenced.tif",
]
for path in paths:
    with rasterio.open(path) as raster:
        print(path, raster.driver, raster.width, raster.height, raster.count)
        print("  CRS:", raster.crs)
        print("  transform:", raster.transform)
'@ | python -
```

The GeoTIFF stores are in separate sample-local coordinate systems and must
not be overlaid as though they describe one physical sample. The fine-stack
export contains raw full-channel integrated SDD3 counts; it does not apply I0
normalization or background subtraction, and its band count values are not a
final normalized XANES product. Existing TIFFs are not replaced unless
`--overwrite` is passed.

## Inspect pixel spectra in QGIS

The spectral TIFFs are data cubes, not ordinary RGB images:

- the stitched overview has 256 detector-channel bands (channels 0-255);
- the fine stack has 168 incident-energy bands.

QGIS may draw a multiband raster as one grayscale band by default. This is only
the canvas renderer; it does not remove the other bands or change the data. Use
the repository plugin to inspect a full pixel spectrum. Install
`qgis_plugins\xanes_spectral_inspector` into the active QGIS profile.

From the repository root in PowerShell:

```powershell
$pluginSource = Resolve-Path "qgis_plugins\xanes_spectral_inspector"
$pluginTarget = Join-Path $env:APPDATA "QGIS\QGIS3\profiles\default\python\plugins\xanes_spectral_inspector"
New-Item -ItemType Directory -Force -Path $pluginTarget | Out-Null
Copy-Item -Path (Join-Path $pluginSource "*") -Destination $pluginTarget -Recurse -Force
```

Restart QGIS, then enable **SGM XANES Spectral Inspector** under
**Plugins → Manage and Install Plugins → Installed**. In QGIS, add the two stitched overview rasters to the project:

```text
Playtest_model\Testmodel_4_quadrant\stitched_output\
    mosaic_intensity_georeferenced.tif
Playtest_model\Testmodel_4_quadrant\stitched_output\
    mosaic_spectral_channels_georeferenced.tif
```

Then follow these steps:

1. Leave `mosaic_intensity_georeferenced.tif` visible for spatial context. It
   is the stitched total-count image.
2. The 256-band spectrum layer can be hidden so it does not cover the
   intensity image. The inspector can read a hidden layer.
3. Choose **Raster → XANES Spectral Inspector**. In the dock's layer list,
   select `mosaic_spectral_channels_georeferenced.tif`.
4. Click **Click map to sample pixel**, then click a valid location on the
   visible intensity map. The inspector samples the same location in the
   selected spectrum layer and plots all 256 channel counts.
5. Set the minimum and maximum channel controls to highlight an interval in
   the plot. **Full range** restores channels 0-255.

For the fine stack, add
`sdd3_integrated_counts_by_energy_georeferenced.tif`, select it in the
inspector, and sample a valid pixel. Its plot contains 168 SDD3 count values
against incident energy in eV.

The QGIS renderer and the spectrum inspector serve different purposes. To
display one detector channel as a map, use the spectral layer's **Properties
→ Symbology** and select that band; a multiband-color renderer can display
three selected bands as RGB. Neither renderer shows a 256-point spectrum at
each map location. The inspector does that, and leaves the source raster
unchanged.

The channel interval controls only highlight the selected range on the
spectrum plot; they do not create or export a spatial channel-range map. A
carbon-specific map also requires a validated detector-channel range for the
carbon feature. The 600 eV acquisition setpoint is not a detector-channel
calibration.

This view is for exploration, not final spectroscopy: the plotted values are
raw counts without validated I0 correction or background subtraction. The
stitched SDD channel axis is not calibrated to eV, so it cannot yet report
eV-calibrated peak positions.
