import json
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project_root / "custom_components" / "entsoe_qh"))

from shared.attributes import build_price_attributes
from shared.constants import (
    ATTR_DATA_TRUNCATED,
    ATTR_PRICE_FIELDS,
    ATTR_PRICES_TODAY,
    ATTR_PRICES_TOMORROW,
    ATTR_RAW_PRICE,
    ATTR_RAW_PRICES_INCLUDED,
    ATTR_TOMORROW_PRICES_INCLUDED,
)


def _make_price_data(entries: int = 40) -> dict[str, object]:
    fields = ["timestamp", "value", ATTR_RAW_PRICE]
    today = [[i * 900, float(i), float(i)] for i in range(entries)]
    tomorrow = [[86400 + i * 900, float(i), float(i)] for i in range(entries)]
    return {
        ATTR_PRICE_FIELDS: fields,
        ATTR_PRICES_TODAY: today,
        ATTR_PRICES_TOMORROW: tomorrow,
        "updated_at": "2024-01-01T00:00:00+00:00",
    }


def test_build_price_attributes_preserves_full_payload_without_truncation():
    data = _make_price_data(entries=200)
    attributes = build_price_attributes(
        data=data,
        fields_key=ATTR_PRICE_FIELDS,
        today_key=ATTR_PRICES_TODAY,
        tomorrow_key=ATTR_PRICES_TOMORROW,
        size_limit=10_000,
    )

    assert attributes[ATTR_RAW_PRICES_INCLUDED] is True
    assert attributes[ATTR_TOMORROW_PRICES_INCLUDED] is True
    assert ATTR_DATA_TRUNCATED not in attributes
    assert attributes[ATTR_PRICE_FIELDS] == data[ATTR_PRICE_FIELDS]
    assert attributes[ATTR_PRICES_TODAY] == data[ATTR_PRICES_TODAY]
    assert attributes[ATTR_PRICES_TOMORROW] == data[ATTR_PRICES_TOMORROW]


def test_build_price_attributes_reduces_payload_progressively():
    data = _make_price_data(entries=200)

    base = build_price_attributes(
        data=data,
        fields_key=ATTR_PRICE_FIELDS,
        today_key=ATTR_PRICES_TODAY,
        tomorrow_key=ATTR_PRICES_TOMORROW,
        size_limit=10_000,
    )
    base_size = len(json.dumps(base))

    without_raw = build_price_attributes(
        data=data,
        fields_key=ATTR_PRICE_FIELDS,
        today_key=ATTR_PRICES_TODAY,
        tomorrow_key=ATTR_PRICES_TOMORROW,
        size_limit=base_size - 1,
    )
    assert without_raw[ATTR_RAW_PRICES_INCLUDED] is False
    assert without_raw[ATTR_TOMORROW_PRICES_INCLUDED] is True
    assert without_raw[ATTR_DATA_TRUNCATED] is True

    without_tomorrow = build_price_attributes(
        data=data,
        fields_key=ATTR_PRICE_FIELDS,
        today_key=ATTR_PRICES_TODAY,
        tomorrow_key=ATTR_PRICES_TOMORROW,
        size_limit=max(len(json.dumps(without_raw)) - 50, 1),
    )
    assert without_tomorrow[ATTR_TOMORROW_PRICES_INCLUDED] is False
    assert without_tomorrow[ATTR_DATA_TRUNCATED] is True

    limited_today = build_price_attributes(
        data=data,
        fields_key=ATTR_PRICE_FIELDS,
        today_key=ATTR_PRICES_TODAY,
        tomorrow_key=ATTR_PRICES_TOMORROW,
        size_limit=max(len(json.dumps(without_tomorrow)) // 2, 1),
    )
    assert limited_today[ATTR_TOMORROW_PRICES_INCLUDED] is False
    assert limited_today[ATTR_RAW_PRICES_INCLUDED] is False
    assert limited_today[ATTR_DATA_TRUNCATED] is True
    assert len(limited_today[ATTR_PRICES_TODAY]) < len(without_tomorrow[ATTR_PRICES_TODAY])


def test_build_price_attributes_handles_tiny_budget():
    data = _make_price_data()
    attributes = build_price_attributes(
        data=data,
        fields_key=ATTR_PRICE_FIELDS,
        today_key=ATTR_PRICES_TODAY,
        tomorrow_key=ATTR_PRICES_TOMORROW,
        size_limit=50,
    )

    assert attributes[ATTR_PRICES_TODAY] == []
    assert attributes[ATTR_TOMORROW_PRICES_INCLUDED] is False
    assert attributes[ATTR_RAW_PRICES_INCLUDED] is False
    assert attributes[ATTR_DATA_TRUNCATED] is True
