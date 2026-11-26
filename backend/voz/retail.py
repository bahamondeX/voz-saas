"""Customer-facing VOZ tariffs. Legacy accounting units stay private and stable."""
from decimal import Decimal

from .metering import rates

# Fixed commercial denomination; not a live currency exchange quote.
PEN_CENTS_PER_UNIT = 4


def customer_cents(units):
    return int(units) * PEN_CENTS_PER_UNIT


def minute_pen(rate):
    return format(Decimal(str(rate)) * PEN_CENTS_PER_UNIT, '.4f')


def customer_rates():
    internal = rates()
    return {"plan": internal["plan"], "currency": "PEN",
            "minutePen": minute_pen(internal["minuteUsd"]),
            "meteringEnabled": internal["meteringEnabled"],
            "billingRule": "Cobro por segundos; cargo mínimo y redondeo en incrementos de S/ 0.04 por llamada."}
