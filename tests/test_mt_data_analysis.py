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
    assert np.isclose(rows[1]["alpha_next"], 35.22554)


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
    assert np.isclose(rows[1]["alpha_next"], 89.23348)


def test_modem_fields_are_independent_finite_and_full_tokens():
    rows = parse_modular_nlcg_log("""
Completed NLCG iteration 7
Timer: ' NLCG Iteration  ' Elapsed Time: 00:35:23:39062500
Timer: 'Forward' Elapsed Time: 00:00:23:982177728
with : lambda=+2d+0 rms=+.3D+01 unknown=2 m2= 1. f = 11e0 alpha=************
Completed NLCG iteration 8
Timer: ' NLCG Iteration ' Elapsed Time: 00:00:00:982177728
with: f=1E999 m2=1.0bad rms=3d0 lambda= alpha=1.0D+02
Completed NLCG iteration 9
Timer: ' NLCG Iteration ' Elapsed Time: 00:00:00:982177728bad
with: f=9 m2=0 rms=3 lambda=2 alpha=1.0bad
""")
    assert [row["iteration"] for row in rows] == [7, 8, 9]
    complete, incomplete, malformed = rows
    assert complete["elapsed_seconds"] == 2123.0390625
    assert incomplete["elapsed_seconds"] == 0.982177728
    assert malformed["elapsed_seconds"] is None
    assert complete["alpha_next"] is None and complete["printed"]["alpha"] == "************"
    assert complete["rms_squared"] == 9 and complete["weighted_model_penalty"] == 2 and complete["f"] == 11
    assert "data_misfit" not in complete and "model_roughness" not in complete
    assert incomplete["rms_squared"] == 9 and incomplete["alpha_next"] == 100
    assert all(incomplete[key] is None for key in ("f", "m2", "lambda", "weighted_model_penalty"))
    assert malformed["alpha_next"] is None and malformed["weighted_model_penalty"] == 0


def test_modem_sessions_pair_only_the_current_completed_iteration_and_keep_restart_events():
    text = """
START: f=25 m2=0 rms=5 lambda=10
STARTLS: f=16 m2=0 rms=4 lambda=10 alpha=1
QUADLS: f=9 m2=0 rms=3 lambda=10 alpha=2
Completed NLCG iteration 1
with: f=16 m2=0 rms=4 lambda=10 alpha=3
Restarting NLCG to restore orthogonality
Completed NLCG iteration 2
with: f=19 m2=1 rms=3 lambda=10
Restarting NLCG with the damping parameter updated
to: f=10 m2=1 rms=3 lambda=1 alpha=4
Completed NLCG iteration 3
The initial damping parameter lambda is 2
with: f=1000 rms=1000 m2=1 lambda=5
START: f=36 m2=0 rms=6 lambda=2
Completed NLCG iteration 1
with: f=25 m2=0 rms=5 lambda=2
Completed NLCG iteration 2
Starting line search...
with: f=16 m2=0 rms=4 lambda=2
CUBICLS: f=9 m2=0 rms=3 lambda=2
RELAX: f=9 m2=0 rms=3 lambda=2
Completed NLCG iteration 1
with: f=49 m2=0 rms=7 lambda=3
"""
    rows = parse_modular_nlcg_log(text, include_events=True)
    assert [(row["event"], row["session"], row["iteration"]) for row in rows] == [
        ("start", 1, 0), ("trial", 1, None), ("trial", 1, None), ("accepted", 1, 1),
        ("restart", 1, 1), ("accepted", 1, 2), ("lambda_change", 1, 2),
        ("start", 2, 0), ("accepted", 2, 1), ("trial", 2, None), ("trial", 2, None), ("accepted", 3, 1),
    ]
    accepted = parse_modular_nlcg_log(text)
    assert [row["rms"] for row in accepted] == [4, 3, 5, 7]
    assert accepted[0]["alpha_next"] == 3
    updated = rows[6]
    assert updated["alpha_next"] == 4 and updated["previous_lambda"] == 10 and updated["lambda"] == 1
    assert updated["rms_squared"] == 9 and updated["weighted_model_penalty"] == 1


def test_modem_parser_does_not_promote_start_from_other_named_optimizers():
    start = "START: f=9 rms=3 m2=0 lambda=10 alpha=1\n"
    for optimizer in ("DCG", "LBFGS", "L-BFGS"):
        assert not parse_modular_nlcg_log(start + f"Completed {optimizer} iteration 1\n", include_events=True)
        assert not parse_modular_nlcg_log(f"Mod3DMT -I {optimizer}\n" + start, include_events=True)
    joined = (
        start + "Mod3DMT -I LBFGS\n" + start + "Completed LBFGS iteration 1\n"
        + start + "Completed NLCG iteration 1\nwith: rms=2\n"
    )
    assert [row["event"] for row in parse_modular_nlcg_log(joined, include_events=True)] == [
        "start", "start", "accepted",
    ]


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
