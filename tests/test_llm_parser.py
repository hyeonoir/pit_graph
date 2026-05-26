import pytest

from pipelines.llm_extractor import parse_llm_json


def test_llm_parser_rejects_invalid_json():
    with pytest.raises(ValueError, match="valid JSON"):
        parse_llm_json("not-json")
