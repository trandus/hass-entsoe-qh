from __future__ import annotations

from collections.abc import Sequence
import json
from typing import Any

from .constants import (
    ATTR_DATA_TRUNCATED,
    ATTR_RAW_PRICE,
    ATTR_RAW_PRICES_INCLUDED,
    ATTR_TOMORROW_PRICES_INCLUDED,
    ATTR_UPDATED_AT,
)

ATTRIBUTE_SIZE_LIMIT = 16384


def build_price_attributes(
    data: dict[str, Any],
    fields_key: str,
    today_key: str,
    tomorrow_key: str,
    size_limit: int = ATTRIBUTE_SIZE_LIMIT,
) -> dict[str, Any]:
    fields = list(data.get(fields_key, []))
    today_prices = list(data.get(today_key, []) or [])
    tomorrow_prices = list(data.get(tomorrow_key, []) or [])
    updated_at = data.get(ATTR_UPDATED_AT)

    has_tomorrow_data = len(tomorrow_prices) > 0
    has_raw_column = ATTR_RAW_PRICE in fields

    candidates: list[tuple[dict[str, Any], bool]] = []

    base_payload = _create_payload(
        updated_at=updated_at,
        fields_key=fields_key,
        today_key=today_key,
        tomorrow_key=tomorrow_key,
        fields=fields,
        today_prices=today_prices,
        tomorrow_prices=tomorrow_prices,
        include_raw=has_raw_column,
        include_tomorrow=True,
        today_limit=None,
        tomorrow_limit=None,
    )
    candidates.append((base_payload, False))

    if has_raw_column:
        candidates.append(
            (
                _create_payload(
                    updated_at=updated_at,
                    fields_key=fields_key,
                    today_key=today_key,
                    tomorrow_key=tomorrow_key,
                    fields=fields,
                    today_prices=today_prices,
                    tomorrow_prices=tomorrow_prices,
                    include_raw=False,
                    include_tomorrow=True,
                    today_limit=None,
                    tomorrow_limit=None,
                ),
                True,
            )
        )

    if has_tomorrow_data:
        candidates.append(
            (
                _create_payload(
                    updated_at=updated_at,
                    fields_key=fields_key,
                    today_key=today_key,
                    tomorrow_key=tomorrow_key,
                    fields=fields,
                    today_prices=today_prices,
                    tomorrow_prices=tomorrow_prices,
                    include_raw=has_raw_column,
                    include_tomorrow=False,
                    today_limit=None,
                    tomorrow_limit=None,
                ),
                True,
            )
        )

    if has_raw_column and has_tomorrow_data:
        candidates.append(
            (
                _create_payload(
                    updated_at=updated_at,
                    fields_key=fields_key,
                    today_key=today_key,
                    tomorrow_key=tomorrow_key,
                    fields=fields,
                    today_prices=today_prices,
                    tomorrow_prices=tomorrow_prices,
                    include_raw=False,
                    include_tomorrow=False,
                    today_limit=None,
                    tomorrow_limit=None,
                ),
                True,
            )
        )

    if today_prices:
        sample_sizes = _sample_sizes(len(today_prices))
        for size in sample_sizes:
            candidates.append(
                (
                    _create_payload(
                        updated_at=updated_at,
                        fields_key=fields_key,
                        today_key=today_key,
                        tomorrow_key=tomorrow_key,
                        fields=fields,
                        today_prices=today_prices,
                        tomorrow_prices=tomorrow_prices,
                        include_raw=False,
                        include_tomorrow=False,
                        today_limit=size,
                        tomorrow_limit=0,
                    ),
                    True,
                )
            )

    for payload, truncated in candidates:
        if _payload_fits(payload, size_limit):
            if truncated:
                payload[ATTR_DATA_TRUNCATED] = True
            return payload

    fallback = _create_payload(
        updated_at=updated_at,
        fields_key=fields_key,
        today_key=today_key,
        tomorrow_key=tomorrow_key,
        fields=fields,
        today_prices=[],
        tomorrow_prices=[],
        include_raw=False,
        include_tomorrow=False,
        today_limit=0,
        tomorrow_limit=0,
    )
    fallback[ATTR_DATA_TRUNCATED] = True
    return fallback


def _sample_sizes(length: int) -> list[int]:
    thresholds = []
    current = length // 2
    while current > 0:
        thresholds.append(current)
        current //= 2
    for fixed in (48, 32, 24, 16, 8):
        if fixed < length and fixed not in thresholds:
            thresholds.append(fixed)
    return thresholds


def _prepare_fields(fields: Sequence[Any], include_raw: bool) -> list[Any]:
    if include_raw:
        return list(fields)
    return [field for field in fields if field != ATTR_RAW_PRICE]


def _prepare_prices(
    prices: Sequence[Sequence[Any]],
    include_raw: bool,
    limit: int | None,
) -> list[list[Any]]:
    if not prices or limit == 0:
        return []
    if limit is not None:
        sliced = prices[:limit]
    else:
        sliced = prices
    if include_raw:
        return [list(item) for item in sliced]
    return [list(item[:2]) for item in sliced]


def _create_payload(
    *,
    updated_at: Any,
    fields_key: str,
    today_key: str,
    tomorrow_key: str,
    fields: Sequence[Any],
    today_prices: Sequence[Sequence[Any]],
    tomorrow_prices: Sequence[Sequence[Any]],
    include_raw: bool,
    include_tomorrow: bool,
    today_limit: int | None,
    tomorrow_limit: int | None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        ATTR_UPDATED_AT: updated_at,
        fields_key: _prepare_fields(fields, include_raw),
        today_key: _prepare_prices(today_prices, include_raw, today_limit),
        ATTR_RAW_PRICES_INCLUDED: include_raw and (ATTR_RAW_PRICE in fields),
    }

    include_tomorrow_data = include_tomorrow and len(tomorrow_prices) > 0
    payload[ATTR_TOMORROW_PRICES_INCLUDED] = include_tomorrow_data
    if include_tomorrow_data:
        payload[tomorrow_key] = _prepare_prices(
            tomorrow_prices,
            include_raw,
            tomorrow_limit,
        )
    else:
        payload[tomorrow_key] = []
    return payload


def _payload_fits(payload: dict[str, Any], size_limit: int) -> bool:
    if size_limit <= 0:
        return False
    encoded = json.dumps(payload)
    return len(encoded) <= size_limit

