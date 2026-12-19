# SPDX-License-Identifier: LGPL-3.0-or-later
"""The calculator shows long results in fewer digits, not cut short."""

import pytest
from apps.calculator import CalculatorApp


@pytest.mark.parametrize('expression, shown', (
        ('99999999*99999', '9.9999e+12'),
        ('1/3', '0.3333333333'),
        ('2^70', '1.180592e+21'),
        ('6*7', '42')))
def test_result(expression, shown):
    app = CalculatorApp()
    app.output = expression
    app.touch((0, 200, 230))   # =
    assert app.output == shown
