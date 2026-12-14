app_name = "stock_flow"
app_title = "Stock Flow"
app_publisher = "Rakshi"
app_description = "Maker Checker Stock App"
app_email = "Rakshi@email.com"
app_license = "mit"

# Apps
# ------------------
# required_apps = []

# Home Pages & Website Routing
# -----------------------------
home_page = "home"

website_route_rules = [
    {"from_route": "/", "to_route": "home"},
    {"from_route": "/login", "to_route": "login"},
    {"from_route": "/frapnora", "to_route": "frapnora"},
]

# Role-based default landing pages after login
role_home_page = {
    "Stock Manager": "frapnora",
    "Support Agent": "frapnora",
}

# Scheduled Tasks
# ---------------
scheduler_events = {
    "daily": [
        "stock_flow.tasks.check_low_stock_and_notify"
    ]
}

# Fixtures: Guarantees Print Format, Item Categories, and Stock Order Custom Fields are preserved in Git
# ----------------------------------------------------------------------------------------------------
fixtures = [
    {
        "dt": "Print Format",
        "filters": [["name", "in", ["Order Slip"]]]
    },
    {
        "dt": "DocType",
        "filters": [["name", "in", ["Item Category"]]]
    },
    {
        "dt": "Custom Field",
        "filters": [["dt", "=", "Stock Order"]]
    }
]