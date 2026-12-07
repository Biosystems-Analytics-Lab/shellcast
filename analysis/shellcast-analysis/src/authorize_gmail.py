#!/usr/bin/env python3
"""
One-time Gmail API authorization. Creates the token file the analysis jobs use.

Run in the container with port 8080 published, then open the printed URL in a browser
on the host and approve access:

    docker compose run --rm -p 8080:8080 analysis python src/authorize_gmail.py

Add ``--send-test`` to also email a test message to the configured sender.
"""

import argparse
import logging

from google_auth_oauthlib.flow import InstalledAppFlow
from management import NotificationConfig
from notifications import GmailServices

PORT = 8080

logging.basicConfig(level=logging.INFO)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send-test", action="store_true")
    args = parser.parse_args()

    config = NotificationConfig("SC")
    flow = InstalledAppFlow.from_client_secrets_file(
        config.gmail_api_credential_file, config.scopes
    )
    # Bind to all interfaces so the published Docker port reaches the server. No
    # browser exists in the container, so the URL is printed instead.
    creds = flow.run_local_server(port=PORT, bind_addr="0.0.0.0", open_browser=False)
    with open(config.token_file, "w", encoding="utf-8") as f:
        f.write(creds.to_json())
    print(f"Token saved to {config.token_file}")

    if args.send_test:
        gmail = GmailServices(config)
        service = gmail.get_authenticated_gmail_service()
        gmail.gmail_send_message(
            service,
            config.sender,
            "ShellCast Gmail test",
            "Test email from the ShellCast container.",
        )


if __name__ == "__main__":
    main()
