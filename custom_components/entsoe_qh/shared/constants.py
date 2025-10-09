from __future__ import annotations

DOMAIN = "entsoe_qh"
PLATFORMS: list[str] = ["sensor"]
ENTSOE_API_URL = "https://web-api.tp.entsoe.eu/api"
REQUEST_TIMEOUT = 30

CONF_SECURITY_TOKEN = "security_token"
CONF_DOMAIN = "domain"
CONF_IN_DOMAIN = "in_domain"
CONF_OUT_DOMAIN = "out_domain"
CONF_USE_SEPARATE_DOMAINS = "use_separate_domains"
CONF_CURRENCY = "currency"
CONF_ENERGY_UNIT = "energy_unit"
CONF_CURRENCY_RATE = "currency_rate"
CONF_VAT = "vat"

DEFAULT_DOMAIN = "10YPL-AREA-----S"
DEFAULT_IN_DOMAIN = DEFAULT_DOMAIN
DEFAULT_OUT_DOMAIN = DEFAULT_DOMAIN
DEFAULT_USE_SEPARATE_DOMAINS = False
DEFAULT_CURRENCY = "EUR"
DEFAULT_ENERGY_UNIT = "kWh"

SUPPORTED_CURRENCIES = {"EUR", "PLN"}
SUPPORTED_ENERGY_UNITS = {"kWh", "MWh"}

ENTSOE_DOMAIN_CHOICES: list[tuple[str, str]] = [
    ("Albania", "10YAL-KESH-----5"),
    ("Austria", "10YAT-APG------L"),
    ("Belgia", "10YBE----------2"),
    ("Bośnia i Hercegowina", "10YBA-JPCC-----D"),
    ("Białoruś", "10Y1001A1001A51S"),
    ("Bułgaria", "10YCA-BULGARIA-R"),
    ("Chorwacja", "10YHR-HEP------M"),
    ("Cypr", "10YCY-1001A0003J"),
    ("Czechy", "10YCZ-CEPS-----N"),
    ("Dania", "10YDK-1--------W"),
    ("Dania", "10YDK-2--------M"),
    ("Estonia", "10Y1001A1001A39I"),
    ("Finlandia", "10YFI-1--------U"),
    ("Francja", "10YFR-RTE------C"),
    ("Grecja", "10YGR-HTSO-----Y"),
    ("Gruzja", "10Y1001A1001B012"),
    ("Hiszpania", "10YES-REE------0"),
    ("Holandia", "10YNL----------L"),
    ("Irlandia", "10Y1001A1001A59C"),
    ("Irlandia", "10YIE-1001A00010"),
    ("Litwa", "10YLT-1001A0008Q"),
    ("Luksemburg", "10YLU-CEGEDEL-NQ"),
    ("Łotwa", "10YLV-1001A00074"),
    ("Macedonia Północna", "10YMK-MEPSO----8"),
    ("Malta", "10Y1001A1001A93C"),
    ("Mołdawia", "10Y1001A1001A990"),
    ("Czarnogóra", "10YCS-CG-TSO---S"),
    ("Niemcy", "10YDE-VE-------2"),
    ("Niemcy", "10YDE-RWENET---I"),
    ("Niemcy", "10YDE-EON------1"),
    ("Niemcy", "10YDE-ENBW-----N"),
    ("Norwegia", "10YNO-1--------2"),
    ("Norwegia", "10YNO-2--------T"),
    ("Norwegia", "10YNO-3--------J"),
    ("Norwegia", "10YNO-4--------9"),
    ("Norwegia", "10Y1001A1001A48H"),
    ("Polska", "10YPL-AREA-----S"),
    ("Portugalia", "10YPT-REN------W"),
    ("Rumunia", "10YRO-TEL------P"),
    ("Serbia", "10YCS-SERBIATSOV"),
    ("Słowacja", "10YSK-SEPS-----K"),
    ("Słowenia", "10YSI-ELES-----O"),
    ("Szwajcaria", "10YCH-SWISSGRIDZ"),
    ("Szwecja", "10YSE-1--------K"),
    ("Szwecja", "10Y1001A1001A45N"),
    ("Szwecja", "10Y1001A1001A46L"),
    ("Szwecja", "10Y1001A1001A47J"),
    ("Kosowo", "10Y1001C--00100H"),
    ("Turcja", "10YTR-TEIAS----W"),
    ("Ukraina", "10Y1001C--00003F"),
    ("Ukraina", "10YUA-WEPS-----0"),
    ("Rosja", "10Y1001A1001A49F"),
    ("Rosja (Obwód Kaliningradzki)", "10Y1001A1001A50U"),
    ("Węgry", "10YHU-MAVIR----U"),
    ("Wielka Brytania", "10YGB----------A"),
    ("Włochy", "10Y1001A1001A73I"),
    ("Włochy", "10Y1001A1001A70O"),
    ("Włochy", "10Y1001A1001A71M"),
    ("Włochy", "10Y1001A1001A788"),
    ("Włochy", "10Y1001A1001A75E"),
    ("Włochy", "10Y1001A1001A74G"),
    ("Włochy", "10Y1001A1001A72K"),
    ("Włochy", "10Y1001A1001A77A"),
    ("Włochy", "10Y1001A1001A76C"),
    ("Włochy", "10Y1001A1001A699"),
]

ATTR_PRICES_TODAY = "prices_today"
ATTR_PRICES_TOMORROW = "prices_tomorrow"
ATTR_RAW_PRICE = "price_eur_mwh"
ATTR_UPDATED_AT = "updated_at"
ATTR_PRICE_FIELDS = "prices_fields"
