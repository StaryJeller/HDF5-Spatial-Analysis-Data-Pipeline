# Four-quadrant playtest contract

Place two or more quadrant acquisition directories under this directory. Each
quadrant directory must contain:

```text
one *.h5 file
sdd1_0.bin
sdd2_0.bin
sdd3_0.bin
sdd4_0.bin
mcc_flyer_0.csv        # optional acquisition sidecar
```

Inspected local layout for the NCoT_19 overview:

```text
Testmodel_4_quadrant/
├── 190607_NCoT_19_SW/
├── 192137_NCoT_19_SE/
├── 193707_NCoT_19_NE/
└── 195237_NCoT_19_NW/
```

These raw data are not included in Git. The NCoT_19 NE pt1 fine stack is an
ROI of the same sample, but its spatial alignment requires validation.

Per-quadrant `prototype_output/` and root `stitched_output/` content are local and
ignored by Git.
