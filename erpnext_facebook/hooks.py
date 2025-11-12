app_name = "erpnext_facebook"

app_title = "ERPNext Facebook"

app_publisher = "Generated"

app_description = "Facebook Lead Ads integration for ERPNext (leadgen -> Lead)"

app_email = "dev@example.com"

app_license = "MIT"

# scheduler hooks (stub)
scheduler_events = {
    "daily": [
        "erpnext_facebook.tasks.refresh_tokens"
    ]
}

