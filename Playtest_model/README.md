# Local playtest data

This directory defines the expected local test-data layout. Raw acquisition data
and generated analytical outputs are intentionally excluded from Git because of
their size.

Tracked structure:

```text
Playtest_model/
├── Testmodel_1_quadrant/
│   └── README.md
└── Testmodel_4_quadrant/
    └── README.md
```

Populate these directories locally according to their README files before running
integration workflows. The inspected local playtest uses NCo_7 SW for the
single-quadrant input and NCoT_19 for the four-quadrant overview.

The local `Testmodel_finestack/213657_NCoT_19_SE_pt1_carbon_k_stack` holds
the NCoT_19 SE pt1 raw energy stack. `Testmodel_finestack` and its data are
not tracked in Git. The local `Testmodel_4_quadrant_channels_23_33` contains
previously processed NCoT_19 products, rather than raw quadrant inputs.
