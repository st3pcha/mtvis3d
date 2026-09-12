# Final D-Hexa acceptance: mtvis vs colleague

Date: 2026-09-13.

## Verdict

**PASS WITH KNOWN DIFFERENCES**

No known D-Hexa correctness blocker remains. The final mtvis result has correct
point-by-point topography projection, station coordinates, FEMTIC axis/sign
conventions, refinement levels, internal file counts, resistivity, and observed
data values. The best horizontal alignment with the colleague surface is exactly
`0/0 km`.

The relief surfaces are not numerically identical, but the remaining differences
are explained by confirmed input/configuration and representation differences:
topography sampling density and locations, IDW parameters, mesh nodes, vertical
discretization, coverage/edge extension, and domain size. No mtvis defaults were
tuned to reproduce the colleague mesh.

This was a read-only acceptance pass. Production code and Regular relief were not
changed, `makeDHexaMesh` was not run, and no new performance benchmark was made.

## 1. Exact provenance

Final mtvis artifact:

`B:\Work\GEMRC\Projects\Silchar\Silchar_3D_DHexa\test_mtvis_pointwise\v3`

Colleague result:

`B:\Work\GEMRC\Projects\Silchar\Silchar_3D_DHexa\ver3_north_alp10`

Source topography and station ground truth:

- `B:\Work\GEMRC\Projects\Silchar\Silchar_3D_DHexa\topo_true.dat`
- `B:\Work\GEMRC\Projects\SPL_SILCHAR2023` (40 EDI stations)

The earlier `test_mtvis` forensic report is pre-fix evidence only. Its
`459.397 m RMS / 1.440 km max` geographic-topography displacement is not the
state accepted here.

The unpacked geometry/output files in pointwise `v1`, `v2`, and `v3` are
byte-identical. `v3` is the newest ZIP container after the D-Hexa compression
change. Current production reconstruction, without running the executable,
reproduced these saved hashes:

| Input/identity | SHA-256 |
|---|---|
| saved/current `meshgen.inp` | `cabf8c1b4d559cf4d88e30bbda04ad4633dfcbafc8579fd219c710c788e9a8e9` |
| saved/current `topo.xyz` | `41d29c90b55771639888f86869991d6aa9b940d695957c32259918fe68c96988` |
| `makeDHexaMesh.exe` | `c3df0525ae8a886e46e13bbf9c650208cb8774aaf6c564f77018563e6ecd904b` |

The saved `obs_site.dat` SHA is
`e32964232108486a85a3a8318ce35ec61ac13ba431b25db6b3d0f3bd7cf30f09`;
the current serializer emits SHA
`d39270bdc24fdaa3dae01f2106277a4bcc804a4cf6ddb714697c3b8ae6c8937c`.
Only textual coordinate precision differs: the maximum physical coordinate
difference is `4.99056e-4 m` (`0.000499 m`). This is a benign representation
difference, not stale physical geometry.

The log identifies `makeDHexaMesh Version v2.0.0`. The colleague result lacks its
generator log/executable. Its adjacent generator artifacts are nevertheless
strongly linked to the result: both have `349,903` nodes, `318,243` cells,
`44,124/274,119` air/earth cells, equal sorted resistivity, and matching geometry
after the documented generator/solver X/Y representation exchange.

### Final mtvis settings

| Field | Accepted value | Evidence |
|---|---:|---|
| total / earth / air cells | `267,360 / 210,792 / 56,568` | `MeshData.vtk` cell data |
| nodes | `292,344` | `mesh.dat`, `MeshData.vtk` |
| earth rho / air rho | `500 / 1e10 ohm m` | input and generated resistivity |
| selected periods | `0.1 .. 6309.148264984227 s` | saved pointwise provenance/current callback state |
| depth factor | `4.0` | saved pointwise provenance/current callback state |
| D-Hexa background policy | characteristic station spacing `/3` | current production plan |
| station spacing / core target | `4.851922810 / 1.62 km` | current production plan |
| initial divisions | `13 x 13 x 63` | `meshgen.inp` |
| initial earth / nominal air Z divisions | `48 / 15` | plan and `meshgen.inp` |
| first earth `dz` | `0.089 km` | `meshgen.inp` |
| relief | enabled | `TOPO` block |
| topography | `6,174` points | `topo.xyz` |
| IDW `N / radius / epsilon` | `3 / 3 km / 0.001 km` | `meshgen.inp` |
| EPSG | `32646` | saved/current provenance |
| origin East / North | `545,976 / 2,738,646 m` | saved/current provenance and EDI fit |

## 2. mtvis mesh

The initial horizontal cell widths are `401.726154 km` in FEMTIC X (north) and
`392.380000 km` in FEMTIC Y (east). The physical horizontal domain is
`5,100.940 km` north by `5,222.440 km` east. In common physical coordinates its
approximate bounds are:

- East: `-2,065.244 .. 3,157.196 km`;
- North: `188.906 .. 5,289.846 km`;
- FEMTIC Z downward: `-2,916.260 .. 2,811.840 km`.

There are eight automatic global cuboids with common center
`X/Y/Z = 0.729/0/3.8915 km`, rotation `0°`:

| Level | `a x b x c`, km | safe `lh`, km | intended earth bottom, km |
|---:|---:|---:|---:|
| 8 | `73.46 x 194.96 x 7.783` | `2.353864182692` | `7.783` |
| 7 | `92.20 x 213.70 x 25.447` | `4.707728365385` | `16.615` |
| 6 | `126.34 x 247.84 x 62.077` | `9.415456730769` | `34.930` |
| 5 | `236.74 x 358.24 x 138.035` | `18.830913461538` | `72.909` |
| 4 | `389.94 x 511.44 x 244.839` | `37.661826923077` | `126.311` |
| 3 | `668.94 x 790.44 x 517.017` | `75.323653846154` | `262.400` |
| 2 | `1570.94 x 1692.44 x 1081.401` | `150.647307692307` | `544.592` |
| 1 | `2820.94 x 2942.44 x 2251.713` | `301.294615384615` | `1129.748` |

Actual horizontal-edge distribution from all generated hexahedra (edge-weighted):

| min | P10 | P25 | median | P75 | P90 | max |
|---:|---:|---:|---:|---:|---:|---:|
| `0.7663` | `0.7846` | `1.5327` | `1.5693` | `12.2619` | `100.431` | `401.731 km` |

The global finest sizes are approximately `1.5327/1.5692 km` on the two axes.
The combined minimum `0.7663/0.7846 km` is exactly the intended one additional
obs-site level. No `~0.383 km` level exists, so safe `lh` did not cause an
unintended equality subdivision.

Air/earth is `0.2684` (`26.84%`); air is `21.16%` of all active cells.

## 3. Colleague mesh

The linked colleague generator configuration has:

| Field | Value |
|---|---:|
| total / earth / air cells | `318,243 / 274,119 / 44,124` |
| nodes | `349,903` |
| initial divisions | `18 x 15 x 118` |
| earth / nominal air Z divisions | `100 / 18` |
| first earth `dz` | `0.050 km` |
| earth rho / air rho | `100 / 1e10 ohm m` |
| initial domain E/N | `10,320 / 10,200 km` |
| FEMTIC Z-down range | `-13,107.2 .. 12,045.7 km` |
| cuboids | `5` |
| cuboid center | global `E/N/Z = 545.97615/2738.6459/30 km` |
| IDW `N / radius / epsilon` | `5 / 5 km / 0.001 km` |

Its cuboid sizes/`lh` are `179x49x95.1/4.999`,
`199x69.9x99.1/9.999`, `219x89.9x113.1/19.999`,
`239x109.9x125.1/39.99`, and `259x125x130.1/79.9 km`.

Actual horizontal-edge percentiles are approximately
`min/P10/P25/median/P75/P90/max = 0.620/0.625/1.25/2.5/2.5/40/2560 km`.
Air/earth is `0.1610` (`16.10%`); air is `13.87%` of total cells.

The different rho, domain, initial grid, cuboids, and Z discretization are
configuration differences, not mtvis defects.

## 4. Topography validation

The accepted pointwise path is:

`source lon/lat -> exact EPSG:32646 East/North -> common origin subtraction -> FEMTIC X=north, Y=east, Z=-elevation`.

Direct comparison of all `6,174` source rows with saved `v3/topo.xyz` gives:

| Metric | Residual |
|---|---:|
| horizontal RMS | `3.00065e-8 m` |
| horizontal max | `5.73928e-8 m` |
| elevation RMS | `2.89339e-10 m` |
| elevation max absolute | `5.00222e-10 m` |

This is serialization/numerical precision and decisively excludes the former
`459 m RMS / 1.44 km max` regression.

The exact projected mtvis source covers local FEMTIC X/north
`-90.6794 .. 87.8367 km` and Y/east `-133.1077 .. 120.5612 km`.

### mtvis/source versus colleague topography

| Metric | mtvis/source | colleague |
|---|---:|---:|
| points | `6,174` | `325,542` (`52.73x`) |
| median nearest spacing | `2,598.72 m` | `380.16 m` |
| elevation upward | `4.379 .. 2713.548 m` | `0 .. 2921.018 m` |
| East extent | `412.868 .. 666.537 km` | `410.235 .. 669.187 km` |
| North extent | `2647.967 .. 2826.483 km` | `2645.104 .. 2829.379 km` |

At the `6,174` source positions, nearest colleague samples have elevation
correlation `0.998692`, RMS difference `27.208 m`, median absolute difference
`9.888 m`, and median position separation `153.831 m`. Thus both inputs describe
the same physical terrain, but the colleague file is much denser, slightly wider,
and sampled at different positions.

## 5. Station validation

All 40 EDI stations were mapped to EPSG:32646 and matched to both outputs:

| Comparison | RMS horizontal residual | Max residual |
|---|---:|---:|
| mtvis vs EDI | `0.000383 m` | `0.000833 m` |
| colleague vs EDI | `0.000400 m` | `0.000659 m` |

Identity plus the appropriate origin is the unique valid mapping. Alternative
swap/sign mappings produce RMS errors from `24.50` to `112.41 km`. There is no
origin, axis, sign, ordering, or CRS failure. FEMTIC uses `X=north`, `Y=east`;
the colleague generator's East/North storage and solver's X/Y storage are benign
representations of the same physical coordinates.

`obs_site.dat` station `Z=0` is refinement-center semantics. It is not a claim
that the generated physical relief elevation is zero.

## 6. Refinement and obs_site

Automatic obs-site refinement is enabled for all 40 sites and uses two shared
square levels (oblateness `0`):

| length, km | safe `lh`, km | expected edge, km |
|---:|---:|---:|
| `4.707728365385` | `1.176932091346` | `0.784621394231` |
| `9.415456730769` | `2.353864182692` | `1.569242788462` |

The inner level is one attainable dyadic level finer than the global core.
Direct intersection of the actual relief quads in `depth.vtk` with representative
nearest-neighbour paths gives:

| NN representative | distance, km | surface cells crossed | inner obs coverage | background cells |
|---|---:|---:|---:|---:|
| minimum | `1.9858` | `4` | `100%` | `0` |
| Q25 | `4.1267` | `9` | `100%` | `0` |
| median | `5.1495` | `10` | `100%` | `0` |
| Q75 | `5.6453` | `8` | `83.39%` | `1` |

The minimum count differs from the earlier rho-100/topography-off `/3`
sensitivity case (`6/9/9/8`) because the final rho-500/Tmin-0.1 case has a
different initial grid alignment and a deformed surface. The physical local edge
is still the planned `~0.766-0.785 km`, all four paths use obs refinement, and no
extra/coarser refinement level is present. This is an expected discrete
geometry/alignment effect, not a safe-`lh` failure.

## 7. Generated relief comparison

Both `depth.vtk` surfaces were converted to common EPSG:32646 East/North metres
and elevation upward. Comparisons use linear triangulation of each actual surface:
direct evaluation at 40 stations and uniform physical grids of `81x81` for the
station bbox +10 km, `91x91` for the source-topography extent, and `101x101` for
the full common overlap.

Values below are `mtvis - colleague` in metres.

| Region | mean | median | RMS | median abs | P90 abs | P95 abs | max abs | corr. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 40 stations | `15.70` | `2.94` | `61.73` | `4.28` | `85.75` | `182.70` | `209.10` | `0.98850` |
| station bbox +10 km | `-9.33` | `-0.12` | `79.15` | `22.98` | `140.62` | `183.74` | `414.90` | `0.98480` |
| source-topo extent | `-17.57` | `-5.43` | `166.60` | `72.69` | `256.75` | `351.25` | `1152.19` | `0.94607` |
| full overlap | `125.76` | `44.21` | `261.14` | `191.46` | `356.86` | `356.86` | `1415.53` | `0.93197` |

The much larger full-overlap error must not be read as core accuracy: it is
dominated by different domains, topography coverage, and discrete edge-extension
values.

## 8. Horizontal shift test

The controlled `5x5` test below reports demeaned RMS in metres over the station
bbox +10 km. Columns are delta East; rows are delta North.

| dN / dE, km | -2 | -1 | 0 | +1 | +2 |
|---:|---:|---:|---:|---:|---:|
| -2 | `129.53` | `105.24` | `104.26` | `127.18` | `159.96` |
| -1 | `127.37` | `94.15` | `86.12` | `109.57` | `147.13` |
| 0 | `132.49` | `94.37` | **`79.13`** | `99.31` | `137.93` |
| +1 | `144.86` | `107.90` | `89.75` | `101.89` | `135.47` |
| +2 | `161.43` | `129.35` | `111.40` | `115.68` | `140.23` |

The best shift is exactly `dE=0 km, dN=0 km`; fitted median vertical offset is
`-0.124 m`. There is no CRS/origin translation regression.

## 9. mtvis versus its source topography

This independent check compares actual generated mtvis surface nodes with a
linear triangulation of the exact pointwise-projected source, only inside the
source convex hull:

| nodes | mean | median | RMS | median abs | P90 abs | P95 abs | max abs | corr. |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `9,348` | `-3.42 m` | `-0.08 m` | `51.33 m` | `7.03 m` | `71.80 m` | `111.22 m` | `941.34 m` | `0.99431` |

The large isolated maximum occurs where a coarse `2.60 km` source grid and the
generated cell surface cannot retain a narrow extreme; median/correlation show
that it is not a systematic sign, scale, or horizontal-position error.

Coverage accounting for the `10,868` generated surface nodes:

- `9,348` are inside the exact source convex hull and `1,520` outside
  (`13.99%` outside);
- using the configured `3 km` IDW support, `9,357` have a source point within
  radius and `1,511` do not (`13.90%` extrapolated/edge-extended).

Padding nodes are excluded from the reported core/source accuracy metric.

## 10. observe.dat

| Metric | mtvis | colleague |
|---|---:|---:|
| physical stations (MT union VTF) | `40` | `40` |
| MT station headers | `38` | `38` |
| VTF headers / populated stations | `40 / 27` | `27 / 27` |
| MT rows | `974` | `968` |
| VTF rows | `572` | `574` |
| total rows | `1,546` | `1,542` |
| MT unique frequencies | `30` | `30` |
| VTF unique frequencies | `29` | `29` |

The 13 additional mtvis VTF headers contain zero rows and do not add physical
tipper data. At relative frequency tolerance `2e-6`, only two MT frequencies
(`0.0001585` and `10 Hz`) and one VTF frequency (`10 Hz`) are common. There are
88 common station/frequency/component values.

| Component | matched | max complex abs diff | median relative diff | median colleague/mtvis error ratio |
|---|---:|---:|---:|---:|
| ZXX | `16` | `5.99e-9` | `9.91e-8` | `0.600` |
| ZXY | `14` | `4.77e-8` | `7.88e-8` | `0.626` |
| ZYX | `17` | `4.87e-8` | `7.73e-8` | `0.600` |
| ZYY | `17` | `4.79e-9` | `1.08e-7` | `0.600` |
| TX | `12` | `0` | `0` | `1.000` |
| TY | `12` | `0` | `0` | `1.000` |

Common impedance differences are file-rounding level; common tipper values are
identical. Direct ratio/sign alternatives exclude `x1000`, `pi/2500`, sign
inversion, imaginary conjugation, component swap, and X/Y confusion. Frequency
grids and impedance error floors differ; that is a configuration-policy
difference, not a data-value conversion bug.

## 11. Resistivity and internal file consistency

`MeshData.vtk` contains exactly `210,792` cells at `500 ohm m` and `56,568`
cells at `1e10 ohm m`, totaling `267,360`.

`resistivity_block_iter0.dat` declares `267,360` element mappings and `210,793`
parameter blocks: one shared air block (`1e10`) plus one block for each of the
`210,792` earth cells (`500`). It contains exactly `267,360` mapping rows and
`210,793` parameter rows, with IDs `0..210792`.

Cross-file checks:

- `mesh.dat`: `292,344` nodes and `267,360` elements;
- `MeshData.vtk`: `292,344` points and `267,360` cells;
- `depth.vtk`: `10,868` surface points and `10,372` surface quads;
- `obs_site.dat`: 40 sites; two levels per site; trailing count `0`;
- `observe.dat`: 40 physical stations and the row counts reported above;
- `mesh.dat` versus legacy ASCII float `MeshData.vtk`: maximum coordinate
  text-rounding difference `4.93 m`, RMS per coordinate `0.511 m`, occurring on
  multi-thousand-kilometre padding coordinates; connectivity/counts agree.

The VTK rounding is a benign output representation effect. The solver mesh file
retains the higher-precision coordinates.

### v3 ZIP identity

All ten required members are deflated (`method 8`) and each member is
byte-identical to its extracted v3 copy:

| Member | raw bytes | compressed bytes | identity |
|---|---:|---:|---|
| `meshgen.inp` | `1,293` | `680` | equal |
| `obs_site.dat` | `3,553` | `557` | equal |
| `observe.dat` | `269,219` | `91,999` | equal |
| `control.dat` | `291` | `193` | equal |
| `topo.xyz` | `300,914` | `143,036` | equal |
| `mesh.dat` | `97,703,035` | `15,296,070` | equal |
| `resistivity_block_iter0.dat` | `24,220,933` | `1,877,706` | equal |
| `MeshData.vtk` | `34,352,812` | `8,594,381` | equal |
| `depth.vtk` | `2,050,849` | `320,475` | equal |
| `makeDHexaMesh.log` | `307,459` | `22,583` | equal |
| **total members** | **`159,210,358`** | **`26,347,680`** | **all equal** |

The ZIP file is `26,348,714` bytes including container overhead.

## 12. Estimator

| Quantity | Cells |
|---|---:|
| rough global total estimate | `236,769` |
| actual global-only result | unavailable for this exact rho-500, Tmin-0.1, pointwise-topo provenance |
| actual global + obs-site result | `267,360` |

The estimator includes air but excludes obs-site refinement and residual
`makeDHexaMesh` balancing. Therefore estimator accuracy may only be computed
against an actual global-only run. No such exact-provenance saved result exists,
and the prohibited new heavy run was not made. The combined `267,360` value is
reported for context and is deliberately not used as the estimator denominator.

## 13. Cache/output identity and Regular comparison

The existing performance audit establishes that the geometry cache fingerprints
the exact serialized `meshgen.inp`, `obs_site.dat`, optional `topo.xyz`, and
executable bytes. Export-only changes rebuild `observe.dat`, `control.dat`, and
the archive without reusing stale export content.

The retained controlled `/3` cold/warm evidence reports `251,839` cells on both
paths and byte-identical geometry/output members; warm reuse skipped the
executable. The pointwise `v1/v2/v3` extracted files are likewise identical.
ZIP deflate level 3 changes container compression only, not member bytes or
physical geometry.

For current UI arithmetic:

- actual generated D-Hexa total: `267,360` (global + obs-site);
- current Regular FEMTIC total: `1,376,802`
  (`1,048,992` earth + `327,810` generated air);
- D-Hexa is `80.6%` smaller.

The internal D-Hexa reference envelope (`583,968` earth cells for this plan) is
not used as the denominator.

## 14. Difference classification

| Difference | Class | Evidence/meaning |
|---|---|---|
| topography `6,174` vs `325,542` points and different sample positions | **A. EXPECTED CONFIGURATION DIFFERENCE** | confirmed from files; same broad terrain, different density |
| IDW `3/3/0.001` vs `5/5/0.001 km` | **A** | confirmed `meshgen.inp` values |
| initial grids, cuboids, domains, and vertical divisions | **A** | confirmed from generator inputs/meshes |
| mtvis rho `500` vs colleague rho `100 ohm m` | **A** | confirmed input/output values |
| frequency grids and impedance error floors | **A** | values agree where grids overlap |
| local mtvis coordinates vs absolute colleague UTM | **B. BENIGN REPRESENTATION DIFFERENCE** | common physical coordinates agree |
| generator East/North vs FEMTIC solver X=north/Y=east | **B** | explicit axis convention; station tests pass |
| current/saved obs-site text precision (`0.000499 m` max) | **B** | sub-millimetre formatting only |
| 40 VTF headers with 13 empty blocks vs 27 populated headers | **B** | same 27 physical tipper stations |
| legacy ASCII VTK coordinate rounding | **B** | counts/connectivity agree; higher-precision solver mesh retained |
| v2/v3 ZIP byte difference | **B** | extracted members identical; compression container only |
| final relief-path `4/9/10/8` vs earlier topo-off `/3` `6/9/9/8` | **A** | different initial-grid alignment/relief case; planned local edge and level are correct |
| colleague generator executable/build identity | **D. UNKNOWN / NOT PROVABLE** | generator log/binary absent |
| exact colleague IDW denominator and edge-extension implementation | **D** | source/build absent |
| exact-provenance mtvis global-only actual for estimator accuracy | **D** | no saved result; no new run permitted |
| confirmed current mtvis correctness bug | **none** | all required correctness invariants pass |

## 15. Remaining relief difference

The first remaining mtvis/colleague divergence is already present in the input
sampling: mtvis uses the exact 6,174-point source with a median spacing of
`2.60 km`, while the colleague uses 325,542 different positions at `0.38 km`.
The confirmed `N/radius` values then select different local neighbourhoods.

After that, different horizontal nodes, first-earth thickness (`89` vs `50 m`),
vertical growth/divisions, cuboids, and domains change both deformation and the
places where the surface is represented. Outside topography support, different
coverage and discrete edge extension dominate. These mechanisms explain why
station/core correlations stay high while full-overlap RMS is much larger.

There is no evidence of a remaining CRS double transform, origin error,
East/North swap, Z-sign error, elevation-unit error, unintended safe-`lh` level,
observe scaling/sign/component bug, resistivity mismatch, or cache-induced
geometry change.

## 16. Final acceptance statement

The current mtvis D-Hexa implementation is accepted for the tested Silchar case.
The final result is internally consistent and physically registered to the EDI
stations and exact pointwise-projected source topography. Differences from the
colleague mesh are known configuration/representation differences plus explicitly
listed unavailable provenance details; none is a confirmed mtvis correctness bug.

**Final verdict: PASS WITH KNOWN DIFFERENCES.**
