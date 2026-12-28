"""Each account's network egress has to show on the screen.

The risk of being blocked does not come from several sessions on the same account
— providers live with that — but from **several accounts leaving through the same
address**, which is the natural state of a gateway with all of them registered.
The model already knew how to compute that link and nothing on the dashboard
showed it, so the operator would only find out about the problem after the
provider did.

These tests pin down two decisions:

- sharing the address only becomes a warning from the **second** account on:
  alone, it is the only owner of that IP and there is nothing to flag;
- the dashboard is read-only — the gateway is what routes the request.
"""

import json
import unittest

from nine_rtksync.models import ConnectionRecord
from nine_rtksync import render
from nine_rtksync.i18n import translate

OWN_EGRESS = translate("egress.bound", "pt")
# Up to the number of accounts, which differs from case to case.
SHARED = translate("egress.shared", "pt").split("{count}")[0]
ONLY_ACCOUNT = translate("egress.single", "pt")


def connection(name: str, **data) -> ConnectionRecord:
    return ConnectionRecord(
        id=name,
        provider=data.pop("provider", "groq"),
        name=name,
        created_at="2026-01-01",
        updated_at="2026-01-01",
        data_raw=json.dumps(data),
    )


def bound_connection(name: str, pool: str) -> ConnectionRecord:
    return connection(
        name,
        apiKey="gsk_x",
        providerSpecificData={"proxyPoolId": pool, "connectionProxyEnabled": True},
    )


def shared_connection(name: str) -> ConnectionRecord:
    return connection(name, apiKey="gsk_x", providerSpecificData={})


class TestBindingIsShown(unittest.TestCase):
    def html(self, connections):
        return render.render_connections_table(connections, refresh_margin=900, lang="pt")

    def test_a_bound_account_shows_its_own_pool(self):
        h = self.html([bound_connection("Account A", "pool-a")])
        self.assertIn("pool-a", h)
        self.assertIn(OWN_EGRESS, h)

    def test_two_accounts_on_the_gateway_address_raise_a_warning(self):
        h = self.html([shared_connection("Account A"), shared_connection("Account B")])
        self.assertIn(SHARED, h)
        # bg-warning-subtle, not text-bg-warning-subtle: the latter does NOT exist in
        # Bootstrap 5.3.3 (there is only text-bg-warning, without the suffix), so the
        # badge rendered with no background at all -- loose text where there should be
        # a highlight. The test pinned the nonexistent class, and so the defect went
        # through green.
        self.assertIn("bg-warning-subtle", h, "the state that matters has to stand out")

    def test_a_single_account_sharing_is_not_a_warning(self):
        # A lone account is the only owner of that IP: there is nothing to warn about.
        h = self.html([shared_connection("Lone account")])
        self.assertIn(ONLY_ACCOUNT, h)
        self.assertNotIn("bg-warning-subtle", h)

    def test_a_bound_account_does_not_count_toward_the_warning(self):
        # Two accounts, but only one shares: there are not yet two on the same IP.
        h = self.html([bound_connection("Account A", "pool-a"), shared_connection("Account B")])
        self.assertNotIn(SHARED, h)

    def test_three_sharing_accounts_report_the_real_count(self):
        h = self.html([shared_connection("A"), shared_connection("B"), shared_connection("C")])
        self.assertIn("3", h)

    def test_a_local_instance_has_no_egress_mark(self):
        # A local instance does not go out to the provider: the mark does not apply.
        local = connection(
            "Ollama",
            provider="openai-compatible-chat-ollama-local",
            baseUrl="http://127.0.0.1:11434/v1",
            apiKey="placeholder",
        )
        h = self.html([local])
        self.assertNotIn(OWN_EGRESS, h)
        self.assertNotIn(SHARED, h)


class TestDashboardNeverWrites(unittest.TestCase):
    def test_the_pool_name_is_escaped(self):
        # The name comes from the gateway database: treat it as text, never as HTML.
        h = render.render_connections_table(
            [bound_connection("Account", '<img src=x onerror=alert(1)>')], refresh_margin=900, lang="pt"
        )
        self.assertNotIn("<img src=x", h)
        self.assertIn("&lt;img", h)


if __name__ == "__main__":
    unittest.main()
