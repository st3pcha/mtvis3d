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
    model_data = MTDataset(stations=[_station("synthetic-station00", 1.0, 2.0, 2.0)])
    obs_data = MTDataset(stations=[_station("synthetic-station00-extended", 1.0, 2.0, 1.0)])

    rms = InversionAnalysis(obs_data, model_data).main_comp_station_rms(is_mean=False)

    assert len(rms) == 2
    assert rms[0].shape == (1,)
    assert np.isclose(rms[0][0], np.sqrt(0.5))


def test_parse_modular_nlcg_log_reads_final_iteration_values():
    text = """
 The initial damping parameter lambda is  1.0E+01
  STARTLS: f=1.800000E+01 m2=2.000000E-01 rms=   4.000000 lambda=1.000000E+01 alpha=1.200000E+01
Completed NLCG iteration     1
Timer: '                NLCG Iteration'\t\t Elapsed Time: 00:01:02:123456789
     with: f=1.800000E+01 m2=2.000000E-01 rms=   4.000000 lambda=1.000000E+01 alpha=9.000000E+00
  STARTLS: f=1.500000E+01 m2=2.750000E-01 rms=   3.500000 lambda=1.000000E+01 alpha=9.000000E+00
Completed NLCG iteration     2
Timer: '                NLCG Iteration'\t\t Elapsed Time: 00:02:03:234567890
     with: f=1.050000E+01 m2=1.500000E-01 rms=   3.000000 lambda=1.000000E+01 alpha=7.000000E+00
"""

    rows = parse_modular_nlcg_log(text)

    assert len(rows) == 2
    assert rows[0]["iteration"] == 1
    assert np.isclose(rows[0]["rms"], 4.000000)
    assert np.isclose(rows[0]["elapsed_seconds"], 1 * 60 + 2 + 0.123456789)
    assert rows[1]["iteration"] == 2
    assert np.isclose(rows[1]["f"], 10.5)
    assert np.isclose(rows[1]["alpha"], 7.0)


def test_parse_modular_nlcg_log_accepts_spaces_after_equals():
    text = """
  STARTLS: f= 1.800000E+01 m2= 2.000000E-01 rms=   4.000000 lambda= 1.000000E+01 alpha= 1.200000E+01
Completed NLCG iteration     1
     with: f= 1.075000E+01 m2= 1.750000E-01 rms=   3.000000 lambda= 1.000000E+01 alpha= 6.000000E+00
Completed NLCG iteration     2
     with: f= 7.500000E+00 m2= 1.250000E-01 rms=   2.500000 lambda= 1.000000E+01 alpha= 8.000000E+00
"""

    rows = parse_modular_nlcg_log(text)

    assert [row["iteration"] for row in rows] == [1, 2]
    assert np.isclose(rows[0]["f"], 10.75)
    assert np.isclose(rows[0]["m2"], 0.175)
    assert np.isclose(rows[0]["rms"], 3.000000)
    assert np.isclose(rows[1]["lambda"], 10.0)
    assert np.isclose(rows[1]["alpha"], 8.0)


def test_parse_femtic_cnv_reads_convergence_table():
    text = """
     Iter#  Retrial#          Alpha           Damp      Roughness         Misfit            RMS        ObjFunc
         0         0   1.000000e+01   5.000000e-01   8.000000e+00   3.200000e+02   4.000000e+00   1.120000e+03
         1         0   1.000000e+01   8.000000e-01   4.000000e+00   1.800000e+02   3.000000e+00   5.800000e+02
"""

    rows = parse_femtic_cnv(text)

    assert len(rows) == 2
    assert rows[0]["iteration"] == 0
    assert rows[1]["retrial"] == 0
    assert np.isclose(rows[0]["alpha"], 10.0)
    assert np.isclose(rows[1]["damp"], 0.8)
    assert np.isclose(rows[1]["model_roughness"], 4.0)
    assert np.isclose(rows[1]["data_misfit"], 180.0)
    assert np.isclose(rows[1]["rms"], 3.0)
    assert np.isclose(rows[1]["obj_func"], 580.0)


def test_parse_femtic_cnv_maps_columns_by_header_when_distortion_columns_exist():
    text = """
     Iter#  Retrial#          Alpha           Beta           Damp      Roughness     Distortion         Misfit            RMS        ObjFunc
         3         0   1.000000e+01   1.000000e-01   5.000000e-01   3.000000e+00   0.000000e+00   8.000000e+01   2.000000e+00   3.800000e+02
"""

    rows = parse_femtic_cnv(text)

    assert len(rows) == 1
    assert rows[0]["iteration"] == 3
    assert np.isclose(rows[0]["alpha"], 10.0)
    assert np.isclose(rows[0]["beta"], 0.1)
    assert np.isclose(rows[0]["damp"], 0.5)
    assert np.isclose(rows[0]["model_roughness"], 3.0)
    assert np.isclose(rows[0]["distortion"], 0.0)
    assert np.isclose(rows[0]["data_misfit"], 80.0)
    assert np.isclose(rows[0]["rms"], 2.0)
    assert np.isclose(rows[0]["obj_func"], 380.0)


def test_parse_femtic_cnv_maps_columns_by_header_when_gain_rotation_columns_exist():
    text = """
     Iter#  Retrial#          Alpha          Beta1          Beta2           Damp      Roughness           Gain       Rotation         Misfit            RMS        ObjFunc
         4         0   1.000000e+01   1.000000e-01   1.000000e-01   5.000000e-01   2.000000e+00   2.500000e-01   5.000000e-01   2.000000e+01   1.000000e+00   2.200075e+02
"""

    rows = parse_femtic_cnv(text)

    assert len(rows) == 1
    assert rows[0]["iteration"] == 4
    assert np.isclose(rows[0]["beta1"], 0.1)
    assert np.isclose(rows[0]["beta2"], 0.1)
    assert np.isclose(rows[0]["gain"], 0.25)
    assert np.isclose(rows[0]["rotation"], 0.5)
    assert np.isclose(rows[0]["damp"], 0.5)
    assert np.isclose(rows[0]["model_roughness"], 2.0)
    assert np.isclose(rows[0]["data_misfit"], 20.0)
    assert np.isclose(rows[0]["rms"], 1.0)
    assert np.isclose(rows[0]["obj_func"], 220.0075)
