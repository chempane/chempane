"""Alle Lehrbeispiele über beide registrierten Werkzeuge ausführen."""
import asyncio
import json
import re
from pathlib import Path

import pytest

from chempane.remote import create_remote_server
from chempane.server import create_server


def examples():
    docs = Path(__file__).resolve().parents[1] / "docs"
    for path in sorted(docs.glob("lab-*.md")):
        if path.name == "lab-graphics.md":
            continue
        for match in re.finditer(r"```json\n(.*?)\n```", path.read_text(), re.S):
            yield json.loads(match[1])


EXAMPLES = list(examples())


@pytest.fixture(scope="module")
def servers():
    return create_server("pharma"), create_remote_server(("all",))


def test_every_lab_method_has_a_working_example(servers):
    from pydantic import TypeAdapter

    from chempane.calculator.lab import LabRequest

    methods = set(TypeAdapter(LabRequest).json_schema()["discriminator"]["mapping"])
    assert methods == {example["method"] for example in EXAMPLES}


@pytest.mark.parametrize("analysis", EXAMPLES, ids=lambda a: a["method"])
def test_lab_method_local_and_hosted(servers, analysis):
    outputs = []
    for server in servers:
        result = asyncio.run(server.call_tool("calculate_lab", {"analysis": analysis}))
        assert not result.is_error, result.content
        text = result.content[0].text
        assert re.search(r"\d", text) and not re.search(r"\b(nan|inf)\b", text.lower())
        assert len(text) < 30000
        outputs.append(text)
    assert outputs[0] == outputs[1]


def test_lab_rejects_mixed_inputs():
    from chempane.server import calculate_lab

    for analysis in [{"method": "fictional"}, {"method": "area_percent", "areas": [2, 3], "tablets": 2}]:
        with pytest.raises(ValueError):
            calculate_lab(analysis)
