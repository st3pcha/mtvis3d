from mtvis.callbacks_utils import pretty_resistivity_range, safe_slider_range


def test_safe_slider_range_valid():
    assert safe_slider_range(1.0, 5.0) == [1.0, 5.0]


def test_safe_slider_range_invalid_or_none():
    assert safe_slider_range(5.0, 1.0) is None
    assert safe_slider_range(None, 1.0) is None
    assert safe_slider_range(1.0, None) is None


def test_pretty_resistivity_range_rounds_thousands_to_tens():
    assert pretty_resistivity_range(1234.0, 9876.0) == [1230.0, 9880.0]


def test_pretty_resistivity_range_rounds_unit_values_to_integers():
    assert pretty_resistivity_range(12.4, 98.1) == [12.0, 99.0]


def test_pretty_resistivity_range_keeps_subunit_precision():
    assert pretty_resistivity_range(0.123, 0.987) == [0.12, 0.99]
