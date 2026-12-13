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

The HDF5-to-GeoTIFF Spatial Data Pipeline transforms scan data from the
Canadian Light Source Spherical Grating Monochromator (SGM) beamline into
spatial products for inspection and further analysis. It reconstructs
serpentine scans from stage coordinates and silicon drift detector (SDD)
measurements, registers detector rows, and can assemble quadrant scans into
a mosaic. An energy-stack workflow and GeoTIFF export support exploration of
spatially resolved detector signals in geographic information system (GIS)
software.

# Statement of need

Soft X-ray spectromicroscopy can reveal the distribution and composition of
soil organic carbon at small spatial scales. Dor and colleagues used X-ray
fluorescence maps and near-edge X-ray absorption fine structure
spectromicroscopy to study carbon in intact environmental samples
[@dor2025]. Such measurements produce spatial coordinates, detector spectra,
and, for energy stacks, multiple scans at different incident energies.
Researchers need a way to reconstruct these measurements into spatial arrays
before inspecting their variation across a sample.

This project addresses that preparation step for SGM fly-scan data. It is
intended for researchers working with compatible HDF5 stage coordinates and
SDD binary files who want reproducible raster products and a path to GIS-based
inspection. The software is not part of the published study by Dor and
colleagues; that study provides scientific context for the application.

# State of the field

The SGM Beamline Analysis project provides notebooks and scripts for parsing
data, interactive alignment, four-quadrant stitching, normalization, and
spectral analysis [@sgmbeamlineanalysis]. SGMPython provides map and stack
analysis, visualization, and clustering tools [@sgmpython]. This pipeline
focuses on a complementary workflow: reconstructing detector data into
spatial arrays, retaining intermediate Zarr stores, and exporting raster
products for QGIS. These projects are cited as related software, not as
dependencies or evidence of an official affiliation.

# Software design

The Python workflow reads stage positions from HDF5 and detector measurements
from SDD binaries, reconstructs the scan grid, and corrects alternating
serpentine row directions. Rows are registered for each detector independently
before detector signals are combined. For multi-quadrant scans, reconstructed
products are placed on a common grid to create an overview mosaic. Energy
stacks are processed into a Zarr dataset with incident-energy metadata; the
workflow supports resuming compatible partial processing.

Zarr stores preserve multidimensional intermediate data for later processing,
while GeoTIFF exports provide raster layers for GIS tools. A QGIS plugin
provides pixel-level spectral inspection of a multiband energy-stack export.
The repository includes command-line workflows, a synthetic example, tests,
and instructions for running the processing and evaluation steps.

# Research impact

The pipeline provides a repeatable route from compatible acquisition files to
spatial detector-count products, with the potential to support exploratory
analysis of soil samples. The automated synthetic workflow checks a
two-quadrant reconstruction and mosaic. In a local playtest, four NCoT_19
overview quadrants produced a 546-by-562-pixel mosaic, and two energies
(270 and 271 eV) from the NCoT_19 SE pt1 stack were processed, resumed, and
exported. The raw playtest acquisitions are supplied separately and are not
tracked in the repository. These checks demonstrate processing behavior, not
independent scientific validation or external adoption.

# Limitations and next steps

The outputs are registered detector counts, not concentrations or validated
oxidation states. Detector channels are uncalibrated, stack energies are
derived from directory names, and I0 correction, background subtraction, and
final XANES normalization have not been validated. GeoTIFF export assumes
millimeter coordinates and uses a synthetic projected coordinate reference
system. In the inspected NCoT_19 overview, northern-quadrant Y coordinates
snap by approximately 0.455 grid cells. Future work includes validating
spatial alignment and scientific corrections against acquisition records;
the complete 168-energy stack and QGIS interaction remain unverified in the
playtest described above.

# Project evolution and lessons learned

The following course-activity reflections will be completed by the author.

## Modeling Intro

## Analytical Modeling

## Physical Modeling

## Data-Driven Modeling

# AI usage disclosure

Microsoft GitHub Copilot assisted with code development and review,
documentation, and drafting this manuscript. Assistance included code
changes, test development, and writing. GPT-6.1 Terra was used for the current
manuscript work; versions and models used for earlier assistance still need
to be recorded. The author reports manually reviewing AI-assisted code and
validating outputs. Review of the manuscript and other AI-assisted materials,
and confirmation of authorship of the core design decisions, remain to be
completed before a JOSS submission.

# Acknowledgements

The author acknowledges Tom Regier, Jay Dynes, and Linda Vogt of the Canadian
Light Source beamline team; Alexandra Kravchenko and Andrey Guber of Michigan
State University; and Maoz Dor of Ben-Gurion University. The author
acknowledges funding from the United States Department of Agriculture (USDA).
The funding award details and the sponsor's role in the work remain to be
confirmed.

# References
