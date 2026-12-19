# Feature spec: FEMTIC km clipping, core detection, reset

FEMTIC grids use clipping bounds in kilometres. DHEXA refinement can give
adjacent cells different widths, so logical cell counts cannot describe the
horizontal clip of a refined grid.

### UI

- ModEM (`vtkRectilinearGrid`): cell-count fields.
- FEMTIC unstructured grids (DHEXA and tetra): the cell-count fields are hidden
  and a km block is shown instead: X from/to, Y from/to, Z from/to (km, model
  coordinates, Z positive down). On a new grid the fields get the full model
  bounds.
- "Обрезать до ядра" fills these fields; the user can edit them afterwards.
- "Сбросить" sets all ModEM cell counts to 0 and restores full model bounds for
  FEMTIC.

### Clipping of unstructured grids

Whole cells only (`clip_unstructured_by_box_overlap`):

- X/Y: a cell is kept when it reaches into the box interior (tolerance 1e-3 km,
  so a cell that only touches a face is dropped). Nothing inside the box is
  lost. Coarse cells crossing a side face extend beyond it. FEMTIC relief leaves
  horizontal node positions fixed.
- Z: the cell centre must be inside. This limits the extent of cells kept
  below the clipping bound where relief deforms layer boundaries.

### "Обрезать до ядра" — X/Y

| Grid | Stations loaded | X/Y core |
|---|---|---|
| ModEM | any | central run of uniform widths + 1 padding cell per side |
| FEMTIC hexa | yes | station bbox ± 10 % of the longer bbox side (same margin on all sides) |
| FEMTIC hexa | no | XY extent of earth cells whose horizontal size is ≤ the most common size (sizes grouped into dyadic classes by `round(log2(size))`) |
| FEMTIC tetra | yes | station bbox ± 10 % of the longer side |
| FEMTIC tetra | no | not determined; message, fields unchanged |

Earth cells: resistivity finite, > 0 and < `AIR_RESISTIVITY_MIN`. Station
coordinates are the ones already used for the 3D station markers. With a single
station (zero bbox) the hexa mesh rule is used.

The "most common size" was chosen over the median: dense obs_site refinement
can make small cells numerous enough to pull the median below the core size.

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
- Top: ModEM clips above z = 0. FEMTIC uses the highest point of the non-air
  cells to preserve the relief.
- The 150 km cap is one named constant.

Narrow profiles get a shallow W-based bottom. The 150 km cap can cut deep
long-period targets. The clipping fields can be edited after core detection.
