# REFERENCE_MTPY_TOPOGRAPHY

Короткая reference-карта по `mtpy` для topo + ModEM.

## Related mtpy Parts

Local machine paths:

- `C:\Program Files\Python311\Lib\site-packages\mtpy\modeling\modem\model.py`
- `C:\Program Files\Python311\Lib\site-packages\mtpy\modeling\modem\data.py`
- `C:\Program Files\Python311\Lib\site-packages\mtpy\modeling\modem\convariance.py`
- `C:\Program Files\Python311\Lib\site-packages\mtpy\core\mt_stations.py`
- `B:\Work\ModEM_read_output\mt_examples-main\notebooks\mtpy\11_making_modem_inputs.ipynb`

## Reference Pipeline In mtpy

По `mtpy` topo-aware pipeline выглядит так:

1. принять topography surface
2. интерполировать её на model grid
3. добавить air layers
4. записать air/water resistivity в model
5. собрать `.cov` masks из resulting model
6. центрировать станции по mesh cells
7. спроецировать станции на topography
8. записать topo-aware `.dat`

## What Can Be Used As Reference

- общая последовательность шагов
- разделение ответственности между `.ws`, `.cov`, `.dat`
- идея station centering перед station elevation projection
- идея deriving masks from resulting `res_model`
- явная логика `project_stations_on_topography(..., ocean_bottom=False/True)`
- явный north/south flip при записи `.cov`

## What Must Not Be Copied Directly

- конкретная реализация `mtpy`
- форматы входного topo файла один в один
- внутренние классы и архитектурные решения `mtpy`

`mtpy` здесь используется как behavioral reference, а не как code template.

## Important Architecture Differences

- текущие поддерживаемые форматы и обработка рельефа описаны в
  [спецификации ModEM](FEATURE_SPEC_MODEM_TOPOGRAPHY.md)
- текущий проект строится вокруг Dash callbacks и своих data structures
- `model-building` в проекте собирает outputs через текущий UI/export flow,
  а не через архитектуру `mtpy`
- в проекте уже есть собственная логика local `x/y` vs projected `E/N`,
  и это отдельная зона риска

## Important Reference Facts

- В `mtpy.core.mt_stations.project_stations_on_topography`
  есть параметр `ocean_bottom=False` по умолчанию.
  Это означает:
  default reference ближе к sea surface,
  а не к seafloor.

- В `mtpy.modeling.modem.convariance.write_covariance_file`
  перед записью mask blocks делается explicit north/south flip:
  `write_mask_arr = self.mask_arr[::-1, :, :].copy()`.

- В `mtpy.modeling.modem.model.write_model_file`
  файловый порядок модели тоже задаётся отдельно от внутренней структуры массива.
  Поэтому raw `.ws/.cov` нельзя сравнивать как будто у них одна и та же ориентация строк без оговорок.

## Key Reference Takeaway

Самый важный переносимый принцип из `mtpy`:

surface -> model -> masks -> station centering -> station elevation

Не наоборот.
