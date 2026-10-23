import numpy as np

from mtvis.mt_data_analysis import InversionAnalysis, parse_femtic_cnv, parse_modular_nlcg_log
from mtvis.mt_data_structures import Component, ComponentData, FrequencyData, MTDataset, StationData


def _station(name: str, x: float, y: float, value: float) -> StationData:
    component = ComponentData(
        period=1.0,
        component=Component.ZXY,
        real=value,
        imag=0.0,
        error=1.0,
    )
    return StationData(
        name=name,
        lat=0.0,
        lon=0.0,
        x=x,
        y=y,
        z=0.0,
        frequencies=[FrequencyData(period=1.0, zxy=component)],
    )


def test_inversion_analysis_matches_truncated_station_names_by_xy():
    model_data = MTDataset(stations=[_station("S05A-4k-grounded-spe", 1.0, 2.0, 2.0)])
    obs_data = MTDataset(stations=[_station("S05A-4k-grounded-specint", 1.0, 2.0, 1.0)])

    rms = InversionAnalysis(obs_data, model_data).main_comp_station_rms(is_mean=False)

    assert len(rms) == 2
    assert rms[0].shape == (1,)
    assert np.isclose(rms[0][0], np.sqrt(0.5))


def test_parse_modular_nlcg_log_reads_final_iteration_values():
    text = """
 The initial damping parameter lambda is  1.0E+01
  STARTLS: f=1.489560E+01 m2=2.803830E-04 rms=   3.859119 lambda=1.000000E+01 alpha=1.249854E+01
Completed NLCG iteration     1
Timer: '                NLCG Iteration'\t\t Elapsed Time: 00:57:56:982177728
     with: f=1.489560E+01 m2=2.803830E-04 rms=   3.859119 lambda=1.000000E+01 alpha=1.027948E+01
  STARTLS: f=1.317479E+01 m2=3.312989E-04 rms=   3.629253 lambda=1.000000E+01 alpha=1.027948E+01
Completed NLCG iteration     2
Timer: '                NLCG Iteration'\t\t Elapsed Time: 00:57:18:398193344
     with: f=1.145081E+01 m2=5.637784E-04 rms=   3.383071 lambda=1.000000E+01 alpha=3.522554E+01
"""

    rows = parse_modular_nlcg_log(text)

    assert len(rows) == 2
    assert rows[0]["iteration"] == 1
    assert np.isclose(rows[0]["rms"], 3.859119)
    assert np.isclose(rows[0]["elapsed_seconds"], 57 * 60 + 56 + 0.982177728)
    assert rows[1]["iteration"] == 2
    assert np.isclose(rows[1]["f"], 11.45081)
    assert np.isclose(rows[1]["alpha"], 35.22554)


def test_parse_modular_nlcg_log_accepts_spaces_after_equals():
    text = """
  STARTLS: f= 1.489560E+01 m2= 2.803830E-04 rms=   3.859119 lambda= 1.000000E+01 alpha= 1.249854E+01
Completed NLCG iteration     1
     with: f= 8.686514E+00 m2= 6.976297E-03 rms=   2.935430 lambda= 1.000000E+01 alpha= 2.565429E+01
Completed NLCG iteration     2
     with: f= 6.220331E+00 m2= 1.244196E-02 rms=   2.468990 lambda= 1.000000E+01 alpha= 8.923348E+01
"""

    rows = parse_modular_nlcg_log(text)

    assert [row["iteration"] for row in rows] == [1, 2]
    assert np.isclose(rows[0]["f"], 8.686514)
    assert np.isclose(rows[0]["m2"], 6.976297e-3)
    assert np.isclose(rows[0]["rms"], 2.935430)
    assert np.isclose(rows[1]["lambda"], 10.0)
    assert np.isclose(rows[1]["alpha"], 89.23348)


def test_parse_femtic_cnv_reads_convergence_table():
    text = """
     Iter#  Retrial#          Alpha           Damp      Roughness         Misfit            RMS        ObjFunc
         0         0   1.000000e+01   5.000000e-01   1.720325e+02   5.741824e+04   4.292657e+00   7.462149e+04
         1         0   1.000000e+01   8.000000e-01   5.225849e+01   2.695899e+04   2.941393e+00   3.218484e+04
"""

    rows = parse_femtic_cnv(text)

    assert len(rows) == 2
    assert rows[0]["iteration"] == 0
    assert rows[1]["retrial"] == 0
    assert np.isclose(rows[0]["alpha"], 10.0)
    assert np.isclose(rows[1]["damp"], 0.8)
    assert np.isclose(rows[1]["model_roughness"], 52.25849)
    assert np.isclose(rows[1]["data_misfit"], 26958.99)
    assert np.isclose(rows[1]["rms"], 2.941393)
    assert np.isclose(rows[1]["obj_func"], 32184.84)


def test_parse_femtic_cnv_maps_columns_by_header_when_distortion_columns_exist():
    text = """
     Iter#  Retrial#          Alpha           Beta           Damp      Roughness     Distortion         Misfit            RMS        ObjFunc
        12         0   1.000000e+01   1.000000e-01   5.000000e-01   5.275840e+01   0.000000e+00   1.099169e+04   1.878164e+00   1.626753e+04
"""

    rows = parse_femtic_cnv(text)

    assert len(rows) == 1
    assert rows[0]["iteration"] == 12
    assert np.isclose(rows[0]["alpha"], 10.0)
    assert np.isclose(rows[0]["beta"], 0.1)
    assert np.isclose(rows[0]["damp"], 0.5)
    assert np.isclose(rows[0]["model_roughness"], 52.7584)
    assert np.isclose(rows[0]["distortion"], 0.0)
    assert np.isclose(rows[0]["data_misfit"], 10991.69)
    assert np.isclose(rows[0]["rms"], 1.878164)
    assert np.isclose(rows[0]["obj_func"], 16267.53)


def test_parse_femtic_cnv_maps_columns_by_header_when_gain_rotation_columns_exist():
    text = """
     Iter#  Retrial#          Alpha          Beta1          Beta2           Damp      Roughness           Gain       Rotation         Misfit            RMS        ObjFunc
        13         0   1.000000e+01   1.000000e-01   1.000000e-01   5.000000e-01   3.465286e+01   2.176361e-01   5.215924e-01   6.796593e+03   1.476886e+00   1.026189e+04
"""

    rows = parse_femtic_cnv(text)

    assert len(rows) == 1
    assert rows[0]["iteration"] == 13
    assert np.isclose(rows[0]["beta1"], 0.1)
    assert np.isclose(rows[0]["beta2"], 0.1)
    assert np.isclose(rows[0]["gain"], 0.2176361)
    assert np.isclose(rows[0]["rotation"], 0.5215924)
    assert np.isclose(rows[0]["damp"], 0.5)
    assert np.isclose(rows[0]["model_roughness"], 34.65286)
    assert np.isclose(rows[0]["data_misfit"], 6796.593)
    assert np.isclose(rows[0]["rms"], 1.476886)
    assert np.isclose(rows[0]["obj_func"], 10261.89)
