"""All that sets this dashboard apart from its siblings, and nothing more.

The three synchronizers -- 9RTKSync, OmniRTKSync and LiteLlmRTKSync -- are the
same application. What changes between them is color, name, logo, visual
identity and whom each one talks to. This file is the border: past it, no other
module of the package writes a hex color, the product name, the gateway name,
the container prefix or the brand icon. Whoever needs one of these values
imports it from here.

The border exists so it can be checked. `tests/test_identity_isolation.py`
sweeps the whole package and fails on any identity literal outside this file;
`tests/test_siblings_identical.py` compares the common modules byte by byte
with those of the siblings next door. Without this file both tests would be
impossible: the divergence would be diluted across twenty-three files, where
nobody sees it.

With NO internal import, on purpose: any module can import from here without
risk of a cycle, including the ones `i18n` itself uses.
"""

# Product name, as it appears in the tab, the dashboard header and the `User-Agent`.
PRODUCT_NAME = "9RTKSync"

# The gateway this product talks to, in the text the operator reads.
GATEWAY_NAME = "9Router"

# The same gateway as a slug, in the "Provider" column of the virtual keys
# table: the gateway itself issued the key, and leaving the cell empty would
# misalign this table with the other two, which use the same shell.
GATEWAY_PROVIDER = "9router"

# Prefix of this stack's containers (`9rtk-app`, `9rtk-gateway`, ...).
CONTAINER_PREFIX = "9rtk-"

# Default ports. `config.py` still reads the environment: this is only the
# factory value, not a second source of truth.
DASHBOARD_PORT = 8081
METRICS_PORT = 9091

# Brand icon, from the Bootstrap Icons set. Never emoji.
PRODUCT_ICON = "bi-lightning-charge-fill"

# Drawing of the tab icon: the <path> element(s) inside the <g>. The frame
# (viewBox, rect, transform) is common to all three and lives in render.py. The
# whole markup goes here, not just the `d` attribute, because one of the
# siblings draws with two <path>: keeping only `d` would make the favicon
# template stop being the same text in all three.
FAVICON_GLYPH = (
    "<path d='M11.251.068a.5.5 0 0 1 .227.58L9.677 6.5H13a.5.5 0 0 1 .364.843l-8 "
    "8.5a.5.5 0 0 1-.842-.49L6.323 9.5H3a.5.5 0 0 1-.364-.843l8-8.5a.5.5 0 0 1 .615-.09z'/>"
)

# Favicon background, already escaped to fit in a data URI. It is the
# `--surface` token, not `--bg`: the icon is a card on the tab, not the page
# background.
FAVICON_COLOR = "%23102422"

# The nine color roles. They exist in all three dashboards with different
# values; what must NOT change is the set of roles, because one extra token is a
# component only one dashboard knows how to draw. The structural tokens
# (`--text` and the `--bs-*` that make Bootstrap obey) stay in `render.py` with
# the same value in all three: they are not identity.
PALETTE = {
    "--bg": "#091413",          # page background
    "--surface": "#102422",     # card
    "--surface-2": "#16302d",   # card header, chip
    "--line": "#1e413d",        # border
    "--accent": "#2fb8a4",      # primary action
    "--accent-2": "#57d6c4",    # secondary action, highlight
    "--brand-a": "#12806f",     # brand, gradient start
    "--brand-b": "#2fb8a4",     # brand, gradient end
    "--text-dim": "#9fb8b3",    # secondary text
}

# Cookie names. They carry the product slug so the three dashboards can run in
# the same browser, on the same loopback, without one dropping the other's session.
SESSION_COOKIE_NAME = "9rtksync_session"
STATE_COOKIE_NAME = "9rtksync_sso_state"

# The two translation keys that depend on what THIS gateway does. The catalog
# in `i18n.py` is the same text in all three siblings; these two could not be,
# because 9Router and OmniRoute refresh OAuth credentials and LiteLLM only
# inspects -- there is no OAuth to refresh there. Calling all three a "renewal
# scheduler" would leave one of them lying on the screen.
#
# They stay here, and not in the catalog, because this is the file where what
# changes from product to product lives. `i18n.py` lays these on top of the
# common ones.
PRODUCT_LABELS = {
    "en": {
        "cron.title": "Renewal scheduler",
        "cron.result_line": "{inspected} evaluated · {refreshed} renewed ({duration}ms)",
    },
    "pt": {
        "cron.title": "Agendador de renovação",
        "cron.result_line": "{inspected} avaliadas · {refreshed} renovadas ({duration}ms)",
    },
    "es": {
        "cron.title": "Programador de renovación",
        "cron.result_line": "{inspected} evaluadas · {refreshed} renovadas ({duration}ms)",
    },
}
