# D-Hexa performance audit and safe optimizations

Дата: 2026-09-12.

## 1. Итог

- Production bottleneck подтверждён: `makeDHexaMesh` занимает около 86% исторического pointwise Silchar wall time, ZIP — около 14%; Python preparation/postprocess пренебрежимо малы.
- Реализован process-local cache только последней успешной D-Hexa geometry. При совпадении SHA-256 fingerprint executable не запускается, а текущие `observe.dat`, `control.dat` и ZIP пересобираются.
- D-Hexa ZIP переведён с default deflate level 6 на level 3. На точном существующем pointwise artifact set: `4.648 s / 23.023 MB` -> `1.914 s / 26.349 MB`.
- Геометрия, defaults и алгоритм `makeDHexaMesh` не менялись. Regular generation оставлен на прежнем compression default.

## 2. Evidence и baseline

Исторический production baseline предоставлен пользователем для pointwise Silchar (`267360` cells, topo `6174` points):

| Этап | Время, s | Доля total |
|---|---:|---:|
| Topography preparation | 0.018 | 0.05% |
| `makeDHexaMesh` | 32.109 | 85.62% |
| Postprocess | 0.040 | 0.11% |
| Archive | 5.289 | 14.10% |
| Total | ~37.5 | 100% |

Это соответствует текущему production code: callback строит inputs, helper запускает executable, один раз читает `MeshData.vtk` для cell count, пишет ZIP в `BytesIO` и base64-кодирует Dash response.

Дополнительный controlled run после patch выполнен ровно один раз на сохранённых `/3`, topo-off Silchar inputs. Это другой workload, поэтому его абсолютное время нельзя напрямую сравнивать с pointwise baseline:

| Метрика | COLD | WARM |
|---|---:|---:|
| Geometry fingerprint | 0.0026 s | 0.0022 s |
| Input write | 0.0024 s | 0.0015 s |
| `makeDHexaMesh` | 18.3059 s | 0 s, skipped |
| Postprocess | 0.0446 s | 0.0002 s |
| Archive, deflate-3 | 1.8375 s | 1.6732 s |
| Base64/Dash response preparation | 0.0718 s | 0.0704 s |
| Measured helper wall | 20.2692 s | 1.7500 s |
| Cells | 251839 | 251839 |
| Archive size | 20,983,149 B | 20,983,149 B |

Нормализованный COLD before на тех же `/3` artifacts — около `23.05 s`: текущий measured executable/postprocess/response плюс отдельно измеренный old deflate-6 (`4.622 s`). COLD after — `20.27 s`; выигрыш относится к ZIP, не к mesh generation. WARM after — `1.75 s`, на `92.4%` быстрее нормализованного cold-before, потому что executable полностью пропущен.

## 3. Exact production pipeline

| Этап | Production location | Характер | Inputs / outputs и измерение |
|---|---|---|---|
| A. Validation/provenance preparation | `generate_femtic_mesh_callback`, source read и checks | CPU + parsing | Upload/source dataset -> stations/model state; `validation_preparation_seconds`, `provenance_preparation_seconds` |
| B. `meshgen.inp` | `build_femtic_rectangular_meshgen` | CPU serialization | `/3` input 1,204 B; pointwise 1,293 B; `meshgen_serialization_seconds` |
| C. `obs_site.dat` | `build_femtic_obs_site` | CPU serialization | `/3` 4,026 B; pointwise 3,553 B; `obs_site_serialization_seconds` |
| D. `observe.dat` | `build_modem_data_from_stations` -> `read_modem_content` -> `build_femtic_observe_data_from_stations` | CPU parsing/interpolation/serialization | `/3` 184,824 B; pointwise 269,219 B; `observe_serialization_seconds` |
| E. `control.dat` | `build_femtic_basic_control` | CPU serialization | 291 B; `control_serialization_seconds` |
| F. Topography | `_prepare_dhexa_topography` plus meshgen topo serializer | CPU projection/serialization | pointwise `topo.xyz` 300,914 B / 6,174 points; historical 0.018 s; `topography_preparation_seconds` plus B |
| G. Launch | `subprocess.run` | External process launch | Launch overhead is included in H; `subprocess.run` does not expose a separate reliable timestamp |
| H. Execute | `subprocess.run` | External, CPU-bound | Historical pointwise 32.109 s; controlled `/3` cold 18.306 s |
| I. Parse outputs | `_legacy_vtk_cell_count` | Streaming file I/O | Reads `MeshData.vtk` only until `CELLS`; controlled 31,248,699 B file, 0.0446 s cold; skipped warm |
| J. FEMTIC outputs | executable | External CPU + file I/O | `/3`: `mesh.dat` 92,031,745 B, resistivity 22,895,936 B; pointwise: 97,703,035 B and 24,220,933 B |
| K. Archive | `ZipFile.write` | CPU + streaming disk I/O | `/3` raw 146,378,324 B; pointwise raw 159,210,358 B; `archive_seconds` |
| L. Dash response | `BytesIO.getvalue` + base64 | CPU + memory copy | `/3` level-3 ZIP 20,983,149 B -> ~27.98 MB base64; 0.0718 s; `response_preparation_seconds` |
| M. Server total | callback entry -> response | Wall time | `server_total_seconds`; full stage map, sizes, fingerprint and reuse flag logged/stored in generated metrics |

Подробные timing/sizes идут в application log и `dhexa-generated-metrics-store`; UI показывает только compact preparation/executable/postprocess/archive/response summary.

## 4. Repeated work audit

- `MeshData.vtk`: до patch читался ровно один раз на каждое Generate (`_legacy_vtk_cell_count`), не несколько раз внутри одного run. При warm reuse теперь не читается: cell count хранится вместе с successful geometry.
- `depth.vtk`: Python production code его не парсит; файл создаёт executable и `ZipFile.write` потоково добавляет его в архив.
- `mesh.dat` / `resistivity_block_iter0.dat`: Python не reconstruct-ит их повторно. Оба создаются executable и затем один раз stream-read архиватором.
- Topography: geographic point projection выполняется один раз; `topo.xyz` сериализуется один раз. Импортный content hash и cache fingerprint имеют разные контракты; fingerprint дополнительно покрывает точные final geometry bytes.
- Temp copies: inputs записываются один раз. Large executable outputs между temp directories не копируются. Warm archive читается прямо из retained successful directory.
- Archive: собирается один раз. После этого Dash contract требует base64 string; дополнительная in-memory representation остаётся, но measured cost около 0.07 s и не является bottleneck.
- `observe.dat` и `control.dat`: намеренно regenerируются при каждом Generate, потому что это export/data state. Они не инвалидируют geometry.
- До patch executable запускался при каждом нажатии Generate. Это было главное duplicate work; устранено exact serialized-input fingerprint.
- Единственный оставшийся явный serialize->parse cycle: ModEM text из `build_modem_data_from_stations` сразу читается `read_modem_content` перед FEMTIC observe serializer. Location: callback около строк 5217-5248. Он оставлен как стабильная semantic normalization boundary; его время входит в `observe_serialization_seconds` и мало относительно executable/archive.
- SHA: imported topography content SHA считается при import; geometry fingerprint считается один раз на Generate. Executable SHA читается один раз на fingerprint pass (binary 340,348 B), повторного hashing больших output files нет.

## 5. Geometry versus export provenance

Cache key не повторяет UI schema. Он хэширует точные bytes, реально потребляемые executable:

1. `meshgen.inp`: initial X/Y/Z, dimensions, air/earth resistivity, CUBOIDS, center/rotation/lh, TOPO enable/file/N/radius/epsilon.
2. `obs_site.dat`: фактические station coordinates и refinement levels.
3. Optional `topo.xyz`: все final projected point coordinates и elevations после decimation/serialization.
4. SHA-256 текущего `makeDHexaMesh.exe`.

Export/data-only, не входящие в fingerprint:

- `observe.dat`: periods/frequencies, component selection, impedance/tipper floors and errors.
- `control.dat`: solver/thread/control settings.
- ZIP metadata/compression.
- Regular-only controls, потому что D-Hexa path получает geometry из `dhexa-active-plan-store`, а не из Regular grid controls.

Нюансы:

- Shared `rho` входит в `meshgen.inp` как initial resistivity и влияет на geometry-derived resistivity output, поэтому инвалидирует cache даже если coordinates не изменились.
- Period/component selection обычно export-only, но может изменить фактический набор stations в `obs_site.dat`; тогда invalidation корректна. Если serialized `obs_site.dat` не меняется, executable не запускается.

## 6. Cache/reuse lifecycle

- Один process-local cache, одна последняя successful geometry, без database и без global persistent disk cache.
- Cold miss работает в новом `TemporaryDirectory`; прежний successful directory остаётся живым.
- Новый directory публикуется в cache только после successful executable, output validation, cell-count read и archive creation.
- Failed/timeout/incomplete generation удаляет только candidate directory и не повреждает предыдущий cache.
- После successful replacement прежний directory cleanup-ится.
- Process exit cleanup обеспечивается lifecycle `TemporaryDirectory`.
- Lock сериализует D-Hexa cache access и не затрагивает independent Regular generation.

## 7. Explicit invalidation rules

MUST invalidate, поскольку меняют один из exact geometry inputs:

- initial X/Y/Z и dimensions;
- cuboids, center/rotation, `lh`, safe automatic plan, Z-center;
- obs-site enable, selected station geometry, refinement levels;
- relief enable/disable;
- topo final point coordinates, elevations, decimation/physical content;
- N/radius/epsilon;
- origin/projection state, если он меняет serialized local coordinates;
- initial/air resistivity serialized in `meshgen.inp`;
- executable bytes/build identity;
- любое другое будущее изменение final `meshgen.inp`, `obs_site.dat` или `topo.xyz`.

MUST NOT invalidate само по себе:

- Regular-only controls, cells-between, Regular padding/growth;
- impedance/tipper error floors/errors;
- output component selection, пока не меняется serialized obs-site station set;
- observe-only period grid, пока не меняется serialized obs-site station set;
- `control.dat` settings;
- archive-only metadata/compression.

UI staleness и cache validity не смешаны: export-only change требует нового archive/observe, но оставляет geometry reusable.

## 8. Executable audit

Подтверждено по PE/symbol inspection текущего bundled binary:

- PE32+ x86-64 C++ executable, 340,348 B; SHA-256 `C3DF0525AE8A886E46E13BBF9C650208CB8774AAF6C564F77018563E6ECD904B`.
- MinGW-w64 GCC 13.2.0 / `libstdc++-6.dll` / `libgcc_s_seh-1.dll`; PE timestamp 2026-08-05 18:37:05.
- Binary содержит debug/symbol sections, но также compiler-generated optimized variants (`.isra`, `.part`, `.cold`). Exact application compile command и exact `-O` level не доказуемы без build files.
- В repository нет C/C++ source, CMake/Makefile/project files. Binary содержит source symbol `MeshGenerationDHexa.cpp`, но не сам source.
- Нет import/string evidence для OpenMP (`libgomp`), TBB или pthread. Текущий binary считается serial.
- Existing log содержит progress, partition counts и phase names, но не per-phase timings.

Видимые algorithm phases по symbols/log:

- input/initial mesh: `readInputFile`, `calcInitialMeshData`;
- subdivision: `partitionMesh`, `partitionMeshOneTime`, full/horizontal partition functions;
- balancing/connectivity: boundary-plane changes and lower-level connectivity checks;
- topography: `includeTopography`, auxiliary interpolation/land/sea routines;
- cleanup: inactive-element removal and node merge;
- resistivity reconstruction/distribution;
- `mesh.dat`, resistivity, VTK and depth output.

Вероятные hotspots — inference, потому что source отсутствует:

- repeated whole-mesh partition passes: примерно `O(iterations * active elements)`; log показывает восемь non-zero passes для `/3`;
- balancing/connectivity over `std::map`/`std::multimap`/`std::set`: вероятно `O(N log N)` с заметными allocation costs;
- topo interpolation может быть дорогим per-node search, но quadratic behavior без source не подтверждён;
- output writing линейно по nodes/cells.

Optimized candidate не строился: source/build config отсутствуют, текущий binary не доказан как `-O0`, existing parallel support не найден. Оснований для category B replacement нет.

## 9. Archive benchmark

Exact pointwise Silchar set, 159,210,358 raw bytes:

| Mode | Wall, s | CPU, s | ZIP bytes | ZIP/raw |
|---|---:|---:|---:|---:|
| Current deflate-6 | 4.648 | 4.547 | 23,023,090 | 14.46% |
| Moderate deflate-3 | 1.914 | 1.906 | 26,348,714 | 16.55% |
| Stored | 0.562 | 0.563 | 159,211,392 | 100.00% |

Level 3 выбран: `-2.734 s` (`-58.8%` archive wall/CPU) за `+3,325,624 B` (`+14.4%` к compressed archive). Stored отклонён: экономит ещё ~1.35 s, но добавляет ~133 MB.

Крупнейшие pointwise members при current level 6:

| Member | Raw bytes | Compressed bytes | Ratio | Individual wall |
|---|---:|---:|---:|---:|
| `mesh.dat` | 97,703,035 | 13,093,138 | 13.40% | 2.621 s |
| `MeshData.vtk` | 34,352,812 | 7,592,624 | 22.10% | 2.001 s |
| `resistivity_block_iter0.dat` | 24,220,933 | 1,822,194 | 7.52% | 0.253 s |
| `depth.vtk` | 2,050,849 | 273,014 | 13.31% | 0.048 s |
| `topo.xyz` | 300,914 | 138,803 | 46.13% | 0.021 s |
| `observe.dat` | 269,219 | 82,772 | 30.75% | 0.013 s |

Все большие artifacts — compressible text/legacy ASCII VTK; already-compressed members отсутствуют.

## 10. Output identity

Controlled `/3` cold versus warm archive:

- identical member set;
- byte-identical `meshgen.inp`, `obs_site.dat`, `observe.dat`, `control.dat`;
- byte-identical `mesh.dat`, `resistivity_block_iter0.dat`, `MeshData.vtk`, log;
- `251839` cells in both;
- all listed cold outputs byte-identical to retained `/3` baseline.

ZIP compression changes only container compression metadata/bytes. Extracted member bytes and order remain unchanged.

## 11. Tests

Focused tests cover:

1. exact repeat executes once;
2. export-only `observe.dat` change reuses geometry and appears in rebuilt ZIP;
3. control/Regular-only isolation;
4. `meshgen.inp` geometry change invalidates;
5. topo content change invalidates;
6. `obs_site.dat` change invalidates;
7. executable change invalidates;
8. failed generation does not update cache;
9. successful generation safely replaces previous reusable state.

## 12. Risk classification and remaining bottleneck

Implemented A / safe-low risk:

- exact geometry reuse;
- skip repeat VTK cell-count parse on warm path;
- no large temp-to-temp copies;
- rebuild only export/archive for unchanged geometry;
- D-Hexa-only deflate level 3;
- reusable production timing/sizes/fingerprint logging.

Not implemented B / medium risk:

- executable rebuild/replacement;
- parallelism enablement, because none is present and source/build config is absent.

Not implemented C / high risk:

- subdivision/balancing rewrite;
- new parallel algorithm;
- any mesh-resolution/default/geometry change.

Remaining bottleneck:

- COLD: serial `makeDHexaMesh` remains dominant (18-32+ s observed; heavier runs around 100 s remain plausible).
- WARM: ZIP deflate-3 (~1.7-1.9 s) dominates; eliminating it would require a different download/container trade-off and is not justified by the measured size penalty of stored ZIP.
