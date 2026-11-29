import asyncio

import pytest
import respx
from test_platform import env  # noqa: F401

from voz.billing import test_checkout as is_test_checkout
from voz.billing import validate_test_account
from voz.config import settings


def test_test_merchant_preserves_sandbox_even_with_provider_live_flag(env):  # noqa: F811
    s = settings()
    s.mercado_pago_live_mode = True
    s.mercado_pago_test_account = True
    s.acceptance_environment = True
    s.mercado_pago_collector_id = "test-seller"
    with respx.mock as mock:
        mock.get("https://api.mercadopago.com/users/me").respond(
            200, json={"id": "test-seller", "tags": ["test_user"]})
        asyncio.run(validate_test_account())
    assert is_test_checkout()
    s.mercado_pago_test_account = False
    assert not is_test_checkout()


def test_test_merchant_mode_is_refused_outside_acceptance(env):  # noqa: F811
    s = settings()
    s.mercado_pago_test_account = True
    s.acceptance_environment = False
    with pytest.raises(RuntimeError):
        asyncio.run(validate_test_account())


@pytest.mark.parametrize("profile", [
    {"id": "test-seller", "tags": []},
    {"id": "foreign-seller", "tags": ["test_user"]},
])
def test_test_merchant_requires_authoritative_identity_and_tag(env, profile):  # noqa: F811
    s = settings()
    s.mercado_pago_test_account = True
    s.acceptance_environment = True
    s.mercado_pago_collector_id = "test-seller"
    with respx.mock as mock:
        mock.get("https://api.mercadopago.com/users/me").respond(200, json=profile)
        with pytest.raises(RuntimeError):
            asyncio.run(validate_test_account())
