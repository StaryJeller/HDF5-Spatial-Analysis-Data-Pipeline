---
title: 'HDF5-to-GeoTIFF Spatial Data Pipeline for SGM Spectromicroscopy'
authors:
  - name: Lukasz Spiewla
    affiliation: '1'
affiliations:
  - name: Michigan State University
    index: 1
bibliography: paper.bib
---

# Summary

The HDF5-Spatial-Analysis-Data-Pipeline transforms scan data from the Canadian Light Source (CLS) Spherical Grating Monochromator (SGM) X-Ray Absorption Near Edge Structure (XANES) spectroscopy beamline into a spatial product for inspection and further analysis.
It reconstructs serpentine scans from stage coordinates and silicon drift detector (SDD) measurements, registers detector rows, and can assemble quadrant scans into a mosaic. 
An energy-stack workflow and GeoTIFF export support exploration of spatially resolved detector signals in geographic information system (GIS) software.

# Statement of need

Soft X-ray spectromicroscopy can reveal the distribution and composition of soil organic carbon at small spatial scales. Dor and colleagues used X-ray fluorescence maps and near-edge X-ray absorption fine structure spectromicroscopy to study carbon in intact environmental samples [@dor2025].
These measurements produce spatial coordinates, detector spectra, and multiple scans at different incident energies.
Researchers need a way to reconstruct these measurements into spatial arrays in order to correctly align corresponding imagery layers to inspect their variation across a sample.

This project addresses that preparatory step for SGM fly-scan data.
It is intended for researchers working with compatible HDF5 stage coordinates and SDD binary files seeking reproducible raster products and a path to GIS-based spatial statistics analysis. 
The software is intended to build upon spatial processing throughput initially outlined in the published study by Dor; that study provides scientific context for the application.

# State of the field

The SGM Beamline Analysis project provides notebooks and scripts for parsing data, interactive alignment, four-quadrant stitching, normalization, and spectral analysis [@sgmbeamlineanalysis].
SGMPython provides map and stack analysis, visualization, and clustering tools [@sgmpython].
This pipeline focuses on a complementary workflow by reconstructing detector data into spatial arrays, retaining intermediate Zarr stores, and exporting raster products for QGIS analysis.

However, the SGM Beamline Analysis and SGMPython projects do not provide a reproducible methodology to reconstruct and combine detector signals into a spatial product which can be inspected in GIS software alongside additional layered data for raster overlay and analysis.
This pipeline addresses that gap by providing a reproducible workflow, array conversion, and QGIS plugin utility to demonstrate the potential for spatial inspection of SGM detector signals across multiple raster cartesian layering.

# Software design

Scan geometry is obtained from coordinates read with h5py and checked using NumPy for consistent row lengths and alternating scan directions.
For image registration, the pipeline uses NumPy to compare each detector's odd-row count profile with neighboring even rows across discrete, candidate-based subpixel shifts.
The correlation estimates are then smoothed across rows and applied to the spectral channels by interpolation.
Validity masks identify any pixels outside the interpolated range.

For quadrant stitching, NumPy checks coordinate spacing and places each tile on the nearest cells of a common grid without interpolating the image values.
Overlapping valid pixels are averaged by default, and placement residuals are recorded for post-process inspection.
This approach preserves the reconstructed grid while making coordinate snapping visible.

The stack is represented as an xarray dataset and stored in Zarr, retaining detector, spatial, detector-channel, and incident-energy dimensions alongside validity masks and source metadata.
Processing one energy at a time supports resuming compatible partial runs.
Rasterio writes GeoTIFF products for spatial visualization in QGIS and the QGIS plugin provides pixel-level spectral inspection.

# Research impact

The pipeline provides a repeatable route from compatible acquisition files to spatial detector-count products, with the potential to support multi-raster exploratory analysis of soil samples.
The automated synthetic workflow checks a two-quadrant reconstruction and mosaic.

The pipeline provides a repeatable route from compatible SGM acquisition files to spatial detector-count products. 
It supports the preparation of overview mosaics and energy-stack rasters for visual inspection alongside other spatial layers in QGIS.
This workflow enables soil research using X-ray spectromicroscopy to identify differences in spatial patterning of carbon seen in samples described in [@dor2025].

The command-line workflow, intermediate Zarr datasets, and documented evaluation steps provide a basis for reviewing and repeating these processing steps on compatible data. 
This workflow further allows interoperability with other spatial data layers in QGIS, or into other xarray-based workflows for statistical analysis of spatial patterns in soil samples.

# Project evolution and lessons learned

## Modeling Intro

The modeling into helped me refamiliarize myself with python after a few years of not using it. 
I was able to get a better understanding of how to write stronger code through reusable functions and classes. 
This progress was able to be brought back into the pipeline's development to help me settle into using Git and command-line workflows to provide ways to review changes and inspect consistency.

## Analytical Modeling

The analytical modeling intro helped explore mathematical application through code and fitting to synthetic data production. 
Similar synthetic outputs were also used in this project to check whether reconstruction and stitching behave as expected before interpretation of experimental measurements.

## Physical Modeling

Physical modeling to examine simulations and spatial grids directly helped me understand how to apply similar methods through NumPy vectorization and code compilation.
Although the physical modeling pipeline was focused on simulating wave behavior, understanding how a system is represented on a grid and how to manipulate that grid was useful for understanding how to reconstruct and stitch the SGM data.

## Data-Driven Modeling

The data-driven modeling component addressed model evaluation and exploratory statistics.
These concepts are useful for downstream analysis of reconstructed rasters.
While the current stage of the data pipeline brings the outputs through preperatory steps, the following steps will require statistical interpretation to evaluate data assumptions.
This modeling component also helped me develop the pipeline to bring the repository to a state where it could be fitted with enough information to allow another user to reproduce the analysis.

# AI usage disclosure

Microsoft Copilot, GPT-6.1 Terra, assisted with code development and repository review and consolidation.
Assistance included code changes, test development, and repository cleaning.
All code was manually reviewed and validated where AI-assistance was used.

# Acknowledgements

The author acknowledges Tom Regier, Jay Dynes, and Linda Vogt of the CLS SGM beamline team; Alexandra Kravchenko and Andrey Guber of Michigan
State University; and Maoz Dor of Ben-Gurion University. The author
acknowledges funding from the United States Department of Agriculture (USDA).

# References

Canadian Light Source. (2026a). *SGM Beamline Analysis* (revision eb837cb).
https://github.com/Beamlines-CanadianLightSource/SGM_Beamline_Analysis/tree/eb837cb3bf1e5fbe2efeeecdaa2544a8f303dcee

Canadian Light Source. (2026b). *SGMPython* (revision 03e452e).
https://github.com/Beamlines-CanadianLightSource/SGMPython/tree/03e452e9bfbf2927c22b97c0329446d2be3cd406

Dor, M., Regier, T., Arthur, Z., Guber, A. K., & Kravchenko, A. N. (2025).
Micro-scale mapping of soil organic carbon using soft X-ray spectromicroscopy.
*Environmental Chemistry Letters, 23*(2), 381–386.
https://doi.org/10.1007/s10311-024-01817-0

Huang, D. Y.-T., Lowe, D. J., Churchman, G. J., Schipper, L. A., Cooper, A.,
Chen, T.-Y., & Rawlence, N. J. (2021). Characterizing porous microaggregates
and soil organic matter sequestered in allophanic paleosols on Holocene
tephras using synchrotron-based X-ray microscopy and spectroscopy.
*Scientific Reports, 11*, 21310. https://doi.org/10.1038/s41598-021-00109-9

Newman, D. J. (2024). *Zarr storage specification version 2: Cloud-optimized
persistence using Zarr*. NASA Earth Science Data and Information System
Standards Coordination Office. https://doi.org/10.5067/DOC/ESCO/ESDS-RFC-048v1

Open Geospatial Consortium. (2019). *OGC GeoTIFF standard* (19-008r4).
https://docs.ogc.org/is/19-008r4/19-008r4.html

QGIS Development Team. (n.d.). *QGIS Geographic Information System*.
https://qgis.org