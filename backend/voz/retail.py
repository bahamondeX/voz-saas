"""Customer-facing VOZ tariffs. Legacy accounting units stay private and stable."""
from decimal import Decimal
from time import time

from .metering import rates, retail_charge_units

# Fixed commercial denomination; not a live currency exchange quote.
PEN_CENTS_PER_UNIT = 4


def customer_cents(units):
    return int(units) * PEN_CENTS_PER_UNIT


def minute_pen(rate):
    return format(Decimal(str(rate)) * PEN_CENTS_PER_UNIT, '.4f')


def customer_rates():
    internal = rates()
    estimate = None
    if internal["meteringEnabled"]:
        # A planning example using the platform tariff and the same per-call rounding as the ledger.
        low, high, minutes = 30, 60, 5
        charge = customer_cents(retail_charge_units(internal["minuteUsd"], minutes * 60))
        estimate = {
            "asOf": int(time()),
            "direction": "inbound",
            "region": "US",
            "calls": [low, high],
            "minutesPerCall": minutes,
            "minutes": [low * minutes, high * minutes],
            "amountCents": [low * charge, high * charge],
        }
    return {
        "plan": internal["plan"], "currency": "PEN", "minutePen": minute_pen(internal["minuteUsd"]),
        "meteringEnabled": internal["meteringEnabled"], "estimate": estimate,
        "billingRule": "Cobro por segundos; cargo mínimo y redondeo en incrementos de S/ 0.04 por llamada.",
    }
