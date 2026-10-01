# Feature spec: FEMTIC km clipping, core detection, reset

Date: 2026-09-29. Status: implemented on branch `femtic-km-clipping`;
manual UI acceptance pending.

## Problem

"Обрезка модели" did not clip FEMTIC unstructured grids (DHEXA, tetra) in X/Y.
The cell-count fields need logical X/Y edges (`_mtvis_dhexa_logical_x/y_edges`).
`femtic_vtk_loader` stores them only for a non-refined deformed hexa grid
(`nx*ny*(nz_nodes-1) == n_cells`). A real DHEXA mesh (coarse initial grid plus
nested CUBOIDS plus obs_site refinement) has cells of many sizes, so
"N cells from the edge" has no meaning and X/Y clipping was silently skipped.
In addition, `vtkExtractGeometry` with `ExtractBoundaryCellsOn` kept the cells
that touch the box face, so every clip kept one extra cell per side.

Checked on `result_0_iter9.vtk` (370169 hexa cells, no `Level` array): no
logical edges, horizontal clip bounds `None`; the old core button returned about
±2000 km X/Y and 0…4092 km Z.

## Agreed behaviour

### UI

- ModEM (`vtkRectilinearGrid`): the existing cell-count fields, unchanged.
- FEMTIC unstructured grids (DHEXA and tetra): the cell-count fields are hidden
  and a km block is shown instead: X from/to, Y from/to, Z from/to (km, model
  coordinates, Z positive down). On a new grid the fields get the full model
  bounds.
- "Обрезать до ядра" fills these fields; the user can edit them afterwards.
- New "Сбросить" button: ModEM → all cell counts 0; FEMTIC → km fields = full
  model bounds.

### Clipping of unstructured grids

Whole cells only (`clip_unstructured_by_box_overlap`):

- X/Y: a cell is kept when it reaches into the box interior (tolerance 1e-3 km,
  so a cell that only touches a face is dropped). Nothing inside the box is
  lost; coarse cells crossing a side face stick out of it. FEMTIC relief does
  not move nodes horizontally, so core box edges lie on cell boundaries. The
  earlier cell-centre rule stepped walls both in and out and decided cells
  centred exactly on a face by rounding noise.
- Z: the cell centre must be inside. Relief deforms the layers (the 144.3 km
  median edge varies 142.9…144.8 km per column on the test mesh), so the
  overlap rule kept random 32×32×34 km cells below the bottom and left holes.
- Exact slicing was rejected: 119 s and 1.8 M cell pieces on the test file.

### "Обрезать до ядра" — X/Y

| Grid | Stations loaded | X/Y core |
|---|---|---|
| ModEM | any | unchanged: central run of uniform widths + 1 padding cell per side |
| FEMTIC hexa | yes | station bbox ± 10 % of the longer bbox side (same margin on all sides) |
| FEMTIC hexa | no | XY extent of earth cells whose horizontal size is ≤ the most common size (sizes grouped into dyadic classes by `round(log2(size))`) |
| FEMTIC tetra | yes | station bbox ± 10 % of the longer side |
| FEMTIC tetra | no | not determined; message, fields unchanged |

Earth cells: resistivity finite, > 0 and < `AIR_RESISTIVITY_MIN`. Station
coordinates are the ones already used for the 3D station markers. With a single
station (zero bbox) the hexa mesh rule is used.

The "most common size" was chosen over the median: dense obs_site refinement
can make small cells numerous enough to pull the median below the core size.
On the test file the mode is 4 km and the core is X −208…96, Y −57…151 km,
matching the innermost CUBOID of `meshgen.inp` (X −206…94, Y −53…147 km).

### "Обрезать до ядра" — Z (same rule for ModEM and FEMTIC)

```
W       = max(kept X width, kept Y width)
L15     = top of the lowest 15 % of the layers below z = 0 (floor)
bottom  = min(z0 + W, z0 + 150 km, L15)       z0 = first layer edge at/below z = 0
bottom  → snapped to the nearest layer boundary (tie → deeper)
```

- Layers: ModEM Z edges; DHEXA reference column from
  `get_unstructured_vertical_edges`. Tetra has no layers: `bottom = min(W, 150)`
  measured from z = 0, clamped to the model bottom.
- Top: ModEM keeps the old behaviour (cut above z = 0). FEMTIC: highest ground
  point (top of the non-air cells), so the relief is never cut.
- The 150 km cap is one named constant.

Known limits (accepted): narrow profiles get a shallow W-based bottom; deep
long-period targets can be cut by the 150 km cap. The user edits the fields.

## Rejected / deferred

- Cell-count clipping for DHEXA via reconstructed logical edges: meaningless for
  mixed cell sizes.
- Z bottom from the last jump of the layer growth ratio: many grids use one
  ratio.
- Z bottom from resistivity variance or `Sensitivity`: no sharp break on the
  test file; possible future work.
- Top-of-model change for ModEM files with negative `origin_z`: postponed.
