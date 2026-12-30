"""One method per call, with an explicit input schema for each calculation."""

from __future__ import annotations

import re
from typing import Annotated

from pydantic import Field, TypeAdapter

from chempane.calculator import (
    chromatography,
    classical,
    instruments,
    physical,
    precision,
    quality,
    series,
)
from chempane.calculator.working import Working

LabRequest = Annotated[
    classical.ClassicalRequest | instruments.InstrumentRequest | chromatography.ChromatographyRequest
    | physical.PhysicalRequest | quality.QualityRequest | series.SeriesRequest
    | precision.PrecisionRequest,
    Field(discriminator="method"),
]
_ADAPTER = TypeAdapter(LabRequest)
_METHODS = (
    (physical.PhysicalRequest, physical.evaluate),
    (quality.QualityRequest, quality.evaluate),
    (precision.PrecisionRequest, precision.evaluate),
    (series.SeriesRequest, series.evaluate),
    (classical.ClassicalRequest, classical.evaluate),
    (instruments.InstrumentRequest, instruments.evaluate),
    (chromatography.ChromatographyRequest, chromatography.evaluate),
)


def evaluate(analysis: LabRequest) -> Working:
    """Validate direct calls as well as requests from the MCP runtime."""
    request = _ADAPTER.validate_python(analysis)
    for models, calculate in _METHODS:
        if isinstance(request, models):
            try:
                result = calculate(request)
            except ArithmeticError as exc:
                raise ValueError("Calculation out of range. Check units and input values.") from exc
            if re.search(r"\b(?:nan|inf)\b", result.text, re.I):
                raise ValueError("Non-finite result. Check units and input values.")
            return result
    raise ValueError("Unsupported quantitative method.")
