from __future__ import annotations

import asyncio
import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, DecimalException, InvalidOperation, ROUND_HALF_UP
from email.utils import parsedate_to_datetime
from typing import Any, TypeVar
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:  # pragma: no cover - optional outside Home Assistant
    from aiohttp import ClientError, ClientSession
except ModuleNotFoundError:  # pragma: no cover
    ClientSession = None  # type: ignore

    class ClientError(Exception):
        pass

from .constants import (
    ATTR_DURATION_MINUTES,
    ATTR_PRICES_TODAY,
    ATTR_PRICES_TOMORROW,
    ATTR_PRICE_FIELDS,
    ATTR_PRICE_ID,
    ATTR_PRICE_START,
    ATTR_RAW_PRICE,
    ATTR_SERIES,
    ATTR_UPDATED_AT,
    ATTR_VALUE,
    DEFAULT_DOMAIN,
    ENTSOE_API_URL,
    REQUEST_TIMEOUT,
)

PRICE_PRECISION = Decimal("0.0001")
PriceKey = TypeVar("PriceKey")
RESOLUTIONS = {
    "PT5M": 5,
    "PT10M": 10,
    "PT15M": 15,
    "PT20M": 20,
    "PT30M": 30,
    "PT60M": 60,
    "PT1H": 60,
}


class EntsoeApiError(Exception):
    """ENTSO-E could not provide a usable response."""


class EntsoeAuthError(EntsoeApiError):
    """ENTSO-E rejected the credentials."""


class EntsoeNoDataError(EntsoeApiError):
    """ENTSO-E acknowledged a valid request with no matching data."""


class EntsoeRateLimitError(EntsoeApiError):
    """ENTSO-E asked the client to slow down."""

    def __init__(self, retry_after: int | None = None) -> None:
        super().__init__("ENTSO-E rate limit reached")
        self.retry_after = retry_after


@dataclass(frozen=True)
class PricePoint:
    timestamp: datetime
    price_eur_mwh: Decimal | None
    resolution_minutes: int


@dataclass(frozen=True)
class ConvertedPoint:
    start: datetime
    value: Decimal | None
    raw_value: Decimal | None
    resolution_minutes: int
    derived: bool = False

    @property
    def end(self) -> datetime:
        return self.start + timedelta(minutes=self.resolution_minutes)


class EntsoeApiClient:
    def __init__(
        self,
        session: ClientSession | None,
        security_token: str,
        domain: str,
        currency: str,
        energy_unit: str,
        vat: float,
        currency_rate: float,
    ) -> None:
        self.session = session
        self.security_token = security_token
        self.domain = domain
        self.currency = currency
        self.energy_unit = energy_unit
        self.vat = vat
        self.currency_rate = currency_rate
        self.market_timezone_name = (
            "Europe/Warsaw" if domain == DEFAULT_DOMAIN else "Europe/Brussels"
        )
        try:
            self._market_timezone = ZoneInfo(self.market_timezone_name)
        except ZoneInfoNotFoundError:
            self._market_timezone = None

    async def get_converted_prices(self, now: datetime | None = None) -> dict[str, Any]:
        current_time = self._ensure_utc(now)
        return self.build_payload(await self.fetch_market_data(current_time), current_time)

    async def fetch_market_data(self, now: datetime | None = None) -> list[PricePoint]:
        """Return native prices, preserving gaps explicitly supplied by ENTSO-E."""
        lower, upper = self._request_bounds(now)
        xml_text = await self._fetch_prices_xml(
            lower.strftime("%Y%m%d%H%M"), upper.strftime("%Y%m%d%H%M")
        )
        prices = self._parse_prices(xml_text)
        in_range = [
            point for point in prices
            if lower <= point.timestamp
            and point.timestamp + timedelta(minutes=point.resolution_minutes) <= upper
        ]
        if not in_range:
            raise EntsoeApiError("ENTSO-E response contains no usable intervals in the requested days")
        return in_range

    async def _fetch_prices_xml(self, start: str, end: str) -> str:
        params = {
            "securityToken": self.security_token,
            "documentType": "A44",
            "contract_MarketAgreement.type": "A01",
            "in_Domain": self.domain,
            "out_Domain": self.domain,
            "periodStart": start,
            "periodEnd": end,
        }
        try:
            if self.session is not None:
                async with self.session.get(
                    ENTSOE_API_URL, params=params, timeout=REQUEST_TIMEOUT,
                ) as response:
                    self._check_status(response.status, response.headers.get("Retry-After"))
                    return await response.text()
            return await asyncio.to_thread(self._fetch_with_stdlib, params)
        except (ClientError, URLError, TimeoutError, UnicodeError):
            # HTTP errors can include the authenticated URL in their message.
            raise EntsoeApiError("Could not read the ENTSO-E response") from None

    def _fetch_with_stdlib(self, params: dict[str, Any]) -> str:
        request = Request(f"{ENTSOE_API_URL}?{urlencode(params)}")
        try:
            with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                self._check_status(response.getcode(), response.headers.get("Retry-After"))
                return response.read().decode()
        except HTTPError as error:
            self._check_status(error.code, error.headers.get("Retry-After"))
            raise EntsoeApiError("Could not read the ENTSO-E response") from None

    @staticmethod
    def _check_status(status: int, retry_after: str | None) -> None:
        if status in {401, 403}:
            raise EntsoeAuthError("ENTSO-E rejected the credentials") from None
        if status == 429:
            delay = None
            if retry_after:
                try:
                    delay = max(0, int(retry_after))
                except ValueError:
                    try:
                        when = parsedate_to_datetime(retry_after)
                        delay = max(0, int((when - datetime.now(timezone.utc)).total_seconds()))
                    except (TypeError, ValueError, OverflowError):
                        pass
            raise EntsoeRateLimitError(delay) from None
        if status != 200:
            raise EntsoeApiError(f"ENTSO-E returned HTTP {status}") from None

    def market_date(self, timestamp: datetime) -> date:
        instant = self._ensure_utc(timestamp)
        market_zone = self._market_timezone or self._central_european_timezone(instant)
        return instant.astimezone(market_zone).date()

    def market_day_bounds(self, day: date) -> tuple[datetime, datetime]:
        return self._market_midnight(day), self._market_midnight(day + timedelta(days=1))

    def _market_midnight(self, day: date) -> datetime:
        midnight = datetime.combine(day, time.min)
        # Both supported calendars change offset after midnight on transition dates.
        market_zone = self._market_timezone or self._central_european_timezone(
            midnight.replace(tzinfo=timezone.utc)
        )
        return midnight.replace(tzinfo=market_zone).astimezone(timezone.utc)

    def _request_bounds(self, now: datetime | None) -> tuple[datetime, datetime]:
        today = self.market_date(self._ensure_utc(now))
        return self._market_midnight(today), self._market_midnight(today + timedelta(days=2))

    @staticmethod
    def _local_name(tag: str) -> str:
        return tag.rsplit("}", 1)[-1]

    def _parse_prices(self, xml_text: str) -> list[PricePoint]:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            raise EntsoeApiError("ENTSO-E returned invalid XML") from None

        # The market document and acknowledgement schemas use different namespaces.
        for element in root.iter():
            element.tag = self._local_name(element.tag)
        if root.tag == "Acknowledgement_MarketDocument":
            reason_codes = {reason.findtext("code") for reason in root.findall(".//Reason")}
            if reason_codes == {"999"}:
                raise EntsoeNoDataError("No matching price data from ENTSO-E")
            raise EntsoeApiError("ENTSO-E returned an unsuccessful acknowledgement")

        documents = [
            document for document in root.iter("Publication_MarketDocument")
            if document.findtext("type", "A44").strip() == "A44"
        ]
        if not documents:
            raise EntsoeApiError("ENTSO-E did not return a price market document")

        points: dict[tuple[datetime, int], Decimal | None] = {}
        supported_series = False
        for document in self._latest_documents(documents):
            for series in document.findall("TimeSeries"):
                if not self._matches_product(series):
                    continue
                currency = (series.findtext("currency_Unit.name") or "EUR").strip().upper()
                energy_unit = (series.findtext("price_Measure_Unit.name") or "MWH").strip().upper()
                if currency != "EUR" or energy_unit not in {"MWH", "KWH"}:
                    continue
                supported_series = True
                multiplier = Decimal(1000 if energy_unit == "KWH" else 1)
                curve_type = (series.findtext("curveType") or "A01").strip()
                if curve_type not in {"A01", "A03"}:
                    continue
                for period in series.findall("Period"):
                    for point in self._parse_period(period, curve_type, multiplier):
                        key = (point.timestamp, point.resolution_minutes)
                        self._merge_price(points, key, point.price_eur_mwh)
        if not supported_series:
            raise EntsoeApiError("ENTSO-E response has no matching series priced in EUR per MWh or kWh")
        return [
            PricePoint(timestamp, value, resolution)
            for (timestamp, resolution), value in sorted(points.items())
        ]

    def _matches_product(self, series: ET.Element) -> bool:
        contract = (series.findtext("contract_MarketAgreement.type") or "A01").strip()
        return contract == "A01" and all(
            series.findtext(f"{direction}_Domain.mRID", self.domain).strip() == self.domain
            for direction in ("in", "out")
        )

    @staticmethod
    def _latest_documents(documents: list[ET.Element]) -> list[ET.Element]:
        unversioned: list[ET.Element] = []
        latest: dict[tuple[str | None, str], tuple[int, list[ET.Element]]] = {}
        for document in documents:
            identifier = document.findtext("mRID")
            if not identifier:
                unversioned.append(document)
                continue
            try:
                revision = int(document.findtext("revisionNumber", "0"))
            except ValueError:
                revision = 0
            key = (document.findtext("sender_MarketParticipant.mRID"), identifier)
            previous = latest.get(key)
            if previous is None or revision > previous[0]:
                latest[key] = (revision, [document])
            elif revision == previous[0]:
                previous[1].append(document)
        return unversioned + [document for _, group in latest.values() for document in group]

    def _parse_period(
        self, period: ET.Element, curve_type: str, multiplier: Decimal,
    ) -> list[PricePoint]:
        start = self._parse_datetime(period.findtext("timeInterval/start"))
        end = self._parse_datetime(period.findtext("timeInterval/end"))
        resolution = RESOLUTIONS.get((period.findtext("resolution") or "").strip())
        if start is None or end is None or resolution is None:
            return []
        step = timedelta(minutes=resolution)
        count, remainder = divmod(end - start, step)
        # The request covers two market days and the API returns whole days.
        if remainder or not 1 <= count <= timedelta(days=4) // step:
            return []
        starts: dict[int, Decimal | None] = {}
        for point in period.findall("Point"):
            try:
                position = int(point.findtext("position", ""))
            except ValueError:
                if curve_type == "A03":
                    # The next change could occur anywhere in the period.
                    starts.clear()
                    break
                continue
            if not 1 <= position <= count:
                continue
            value = self._parse_price(point.findtext("price.amount"), multiplier)
            self._merge_price(starts, position, value)
        prices = []
        block_value = None
        for position in range(1, count + 1):
            if curve_type == "A01" or position in starts:
                block_value = starts.get(position)
            prices.append(PricePoint(start + (position - 1) * step, block_value, resolution))
        return prices

    @staticmethod
    def _parse_price(text: str | None, multiplier: Decimal) -> Decimal | None:
        if text is None:
            return None
        try:
            value = Decimal(text)
            if not value.is_finite():
                return None
            result = value * multiplier
            result.quantize(PRICE_PRECISION)
            return result
        except DecimalException:
            return None

    @staticmethod
    def _merge_price(
        target: dict[PriceKey, Decimal | None], key: PriceKey, value: Decimal | None,
    ) -> None:
        if key not in target:
            target[key] = value
        elif target[key] != value:
            target[key] = None

    def build_payload(
        self, prices: list[PricePoint], now: datetime | None = None,
    ) -> dict[str, Any]:
        current_time = self._ensure_utc(now)
        today = self.market_date(current_time)
        tomorrow = today + timedelta(days=1)
        lower, upper = self._request_bounds(current_time)

        points_by_resolution: dict[int, list[ConvertedPoint]] = defaultdict(list)
        for point in sorted(prices, key=lambda item: item.timestamp):
            if not lower <= point.timestamp < upper:
                continue
            points_by_resolution[point.resolution_minutes].append(
                ConvertedPoint(
                    point.timestamp,
                    self._convert_price(point.price_eur_mwh),
                    point.price_eur_mwh,
                    point.resolution_minutes,
                )
            )

        series: dict[str, Any] = {}
        for resolution, key in ((15, "quarter_hour"), (30, "half_hour"), (60, "hour")):
            points = (
                self._build_hour_entries(points_by_resolution)
                if resolution == 60 else points_by_resolution.get(resolution, [])
            )
            if points:
                series[key] = self._build_series_from_points(points, resolution, current_time, today)

        today_native = self._native_day(points_by_resolution, today)
        tomorrow_native = self._native_day(points_by_resolution, tomorrow)
        current = self._find_current(today_native, current_time)
        resolution = today_native or tomorrow_native
        return {
            "unit": f"{self.currency}/{self.energy_unit}",
            ATTR_SERIES: series,
            ATTR_PRICE_FIELDS: [ATTR_PRICE_ID, ATTR_PRICE_START, ATTR_VALUE, ATTR_RAW_PRICE],
            ATTR_UPDATED_AT: current_time.isoformat(),
            "schedule_timezone": self.market_timezone_name,
            "schedule_days": {
                "today": self._schedule_day(today_native, today),
                "tomorrow": self._schedule_day(tomorrow_native, tomorrow),
            },
            "current": float(current.value) if current and current.value is not None else None,
            "resolution_minutes": resolution[0].resolution_minutes if resolution else None,
        }

    def _convert_price(self, price: Decimal | None) -> Decimal | None:
        if price is None:
            return None
        try:
            rate = Decimal(1) if self.currency == "EUR" else Decimal(str(self.currency_rate))
            vat = Decimal(1) + Decimal(str(self.vat)) / 100
            if not rate.is_finite() or rate <= 0 or not vat.is_finite() or vat < 0:
                raise InvalidOperation
            divisor = Decimal(1000 if self.energy_unit == "kWh" else 1)
            return (price * rate * vat / divisor).quantize(PRICE_PRECISION, rounding=ROUND_HALF_UP)
        except DecimalException:
            raise EntsoeApiError("Invalid price or ENTSO-E conversion settings") from None

    def _build_series_from_points(
        self,
        points: list[ConvertedPoint],
        resolution: int,
        current_time: datetime,
        today: date,
    ) -> dict[str, Any]:
        current = self._find_current(points, current_time)
        return {
            "current": float(current.value) if current and current.value is not None else None,
            "current_is_derived": current.derived if current and current.value is not None else None,
            ATTR_PRICES_TODAY: self._serialize_prices(self._points_for_day(points, today), resolution),
            ATTR_PRICES_TOMORROW: self._serialize_prices(
                self._points_for_day(points, today + timedelta(days=1)), resolution,
            ),
        }

    def _native_day(
        self, resolutions: dict[int, list[ConvertedPoint]], day: date,
    ) -> list[ConvertedPoint]:
        for resolution in sorted(resolutions):
            points = self._points_for_day(resolutions[resolution], day)
            if points:
                return points
        return []

    def _points_for_day(self, points: list[ConvertedPoint], day: date) -> list[ConvertedPoint]:
        lower, upper = self.market_day_bounds(day)
        return [point for point in points if lower <= point.start and point.end <= upper]

    def _schedule_day(self, points: list[ConvertedPoint], day: date) -> dict[str, Any]:
        lower, upper = self.market_day_bounds(day)
        valid = [point for point in points if point.value is not None]
        status = "no_data"
        if points:
            status = "complete" if self._covers(valid, lower, upper) else "partial"
        return {
            "date": day.isoformat(),
            "status": status,
            "intervals": [
                [point.start.isoformat(), point.end.isoformat(), float(point.value)]
                for point in valid
            ],
        }

    @staticmethod
    def _serialize_prices(points: list[ConvertedPoint], resolution: int) -> dict[str, Any]:
        prices = [point for point in points if point.value is not None]
        return {
            ATTR_DURATION_MINUTES: resolution,
            ATTR_PRICE_ID: [f"PT{resolution}M-{int(point.start.timestamp())}" for point in prices],
            ATTR_PRICE_START: [point.start.isoformat() for point in prices],
            ATTR_VALUE: [float(point.value) for point in prices],
            ATTR_RAW_PRICE: [float(point.raw_value) for point in prices],
        }

    def _build_hour_entries(
        self, resolutions: dict[int, list[ConvertedPoint]],
    ) -> list[ConvertedPoint]:
        result = {point.start: point for point in resolutions.get(60, [])}
        hour = timedelta(hours=1)
        for resolution in sorted(resolutions):
            if resolution >= 60:
                continue
            grouped: dict[datetime, list[ConvertedPoint]] = defaultdict(list)
            for point in resolutions[resolution]:
                if point.raw_value is not None:
                    grouped[point.start.replace(minute=0, second=0, microsecond=0)].append(point)
            for start, points in grouped.items():
                if start in result or not self._covers(points, start, start + hour):
                    continue
                raw_average = sum(point.raw_value * point.resolution_minutes for point in points) / 60
                result[start] = ConvertedPoint(start, self._convert_price(raw_average), raw_average, 60, True)
        return sorted(result.values(), key=lambda point: point.start)

    @staticmethod
    def _covers(points: list[ConvertedPoint], start: datetime, end: datetime) -> bool:
        cursor = start
        for point in points:
            if point.start != cursor:
                return False
            cursor = point.end
        return cursor == end

    @staticmethod
    def _find_current(
        points: list[ConvertedPoint], current_time: datetime,
    ) -> ConvertedPoint | None:
        return next((point for point in points if point.start <= current_time < point.end), None)

    @staticmethod
    def _ensure_utc(value: datetime | None) -> datetime:
        if value is None:
            return datetime.now(timezone.utc)
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @staticmethod
    def _parse_datetime(value: str | None) -> datetime | None:
        if value is None:
            return None
        try:
            parsed = datetime.fromisoformat(value.strip())
        except ValueError:
            return None
        return parsed.astimezone(timezone.utc) if parsed.tzinfo is not None else None

    @staticmethod
    def _central_european_timezone(instant: datetime) -> timezone:
        # Fallback for environments without an IANA database, such as a bare Windows Python.
        year = instant.year
        transitions = []
        for month in (3, 10):
            last_day = calendar.monthrange(year, month)[1]
            last = datetime(year, month, last_day, 1, tzinfo=timezone.utc)
            transitions.append(last - timedelta(days=(last.weekday() + 1) % 7))
        summer = transitions[0] <= instant < transitions[1]
        return timezone(timedelta(hours=2 if summer else 1), name="CEST" if summer else "CET")
