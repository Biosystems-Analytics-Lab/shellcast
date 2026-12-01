"""User and developer email notifications (Gmail API) for the ShellCast forecasts."""

import base64
import logging
import os
import re
from datetime import datetime
from email.message import EmailMessage

import pandas as pd
import utils
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from itsdangerous import URLSafeTimedSerializer
from management import DirectoryConfig, NotificationConfig
from sqlalchemy import create_engine

logger = logging.getLogger(__name__)

PROB_CATS = {1: "Very Low", 2: "Low", 3: "Moderate", 4: "High", 5: "Very High"}
# Spaces before each forecast line of a lease in the email body (HTML).
INDENT = "&nbsp;" * 4


def send_gmail_message(service, message):
    """
    Send an email with the Gmail API.
    Args:
        service: Gmail API service instance
        message (EmailMessage): The message to send
    Returns (dict): Sent message resource, including the message id.
    """
    encoded_message = base64.urlsafe_b64encode(message.as_bytes()).decode()
    return (
        service.users()
        .messages()
        .send(userId="me", body={"raw": encoded_message})
        .execute()
    )


def user_wants_email_notifications(user):
    """True when the user opted in to email alerts and has an address."""
    return user.get("email_pref") == 1 and bool(user.get("email"))


def generate_unsubscribe_token(user_id, email, secret_key):
    """
    Generate a secure unsubscribe token for a user.

    Args:
        user_id (int): The user's ID
        email (str): The user's email address
        secret_key (str): Secret key for token signing

    Returns:
        str: A secure, time-limited unsubscribe token
    """
    serializer = URLSafeTimedSerializer(secret_key)
    token_data = {
        "uid": user_id,
        "email": email,
        "timestamp": datetime.now().isoformat(),
    }
    return serializer.dumps(token_data, salt="email-unsubscribe")


def filter_users_by_preferences(users_data, prob_1d_only=False, state=None):
    """
    Filter users for email notification: email_pref, email address, and probability
    threshold.

    Only email_pref and a non-empty email are required.

    Args:
        users_data: Rows from SelectUserLeaseProbsToday (dicts with email_pref, email,
            prob_*).
        prob_1d_only: If True, only compare prob_1d_perc to prob_pref (e.g. FL).
        state: State code (FL, SC, NC) — for logging only.
    Returns:
        List of user rows that qualify for an email today.
    """
    logger.info(f"Starting to filter {len(users_data)} users")
    filtered_users = []

    for user in users_data:
        email_enabled = user_wants_email_notifications(user)

        logger.debug(
            f"User {user.get('user_id')} notification preferences - email_pref: "
            f"{user.get('email_pref')}, email: {user.get('email')}, "
            f"state: {state}, email_enabled: {email_enabled}"
        )

        # Check if probability preference meets any of the threshold conditions
        if prob_1d_only:
            meets_probability_threshold = (
                user["prob_pref"] is not None  # Ensure prob_pref is not None
                and user["prob_1d_perc"] >= user["prob_pref"]
            )
            logger.debug(
                f"User {user.get('user_id')} 1D probability check - pref: "
                f"{user.get('prob_pref')}, actual: {user.get('prob_1d_perc')}"
            )
        else:
            meets_probability_threshold = user[
                "prob_pref"
            ] is not None and (  # Ensure prob_pref is not None
                user["prob_1d_perc"] >= user["prob_pref"]
                or user["prob_2d_perc"] >= user["prob_pref"]
                or user["prob_3d_perc"] >= user["prob_pref"]
            )
            logger.debug(
                f"User {user.get('user_id')} "
                f"3D probability check - pref: {user.get('prob_pref')}, "
                f"1D: {user.get('prob_1d_perc')}, "
                f"2D: {user.get('prob_2d_perc')}, "
                f"3D: {user.get('prob_3d_perc')}"
            )

        # Include user if they have email notifications enabled and meet probability
        # thresholds
        if email_enabled and meets_probability_threshold:
            filtered_users.append(user)
            logger.debug(f"User {user.get('user_id')} added to filtered list")

    logger.info(f"Filtering complete. {len(filtered_users)} users meet the criteria")
    return filtered_users


class NotificationEmailContentGenerator:
    def __init__(self, notification_config: NotificationConfig, state, data):
        """
        Args:
            List of tuples containing user data
        (user_id, email, phone, prob_pref, email_pref, text_pref, threshold,
         lease_id, area_id, user_code, prob_1d_perc, prob_2d_perc, prob_3d_perc)
        """
        self.notification_config = notification_config
        self.state = state
        self.data = data

    def organize_data_by_email_preference(self):
        """Organize user data by user's email

        Returns:
            Dictionary of user data organized by user's email
            e.g. {
                "example@example.com": [
                    {"lease": "234567", "user_id": 1, "prob_1d_perc": 1,
                    "prob_2d_perc": 1, "prob_3d_perc": 3},
                    {"lease": "234890", "user_id": 1, "prob_1d_perc": 1,
                    "prob_2d_perc": 1, "prob_3d_perc": 3},
                ]
            }
        """
        # Organize user data by user's email
        user_data_by_email = {}
        for data in self.data:
            if not user_wants_email_notifications(data):
                continue

            email = data["email"]
            lease_id = data.get("lease_id")

            # Safely get probability values using .get()
            prob_1d_perc = data.get("prob_1d_perc")
            prob_2d_perc = data.get("prob_2d_perc")
            prob_3d_perc = data.get("prob_3d_perc")

            # Skip if no lease_id
            if not lease_id:
                continue

            lease_data = None
            # Case 1: Only 1D probability exists (e.g. FL)
            if (
                prob_1d_perc is not None
                and prob_2d_perc is None
                and prob_3d_perc is None
            ):
                lease_data = {
                    "lease": lease_id,
                    "user_id": data.get("user_id"),
                    "prob_1d_perc": prob_1d_perc,
                    "prob_days": 1,
                }
            # Case 2: All three probabilities exist
            elif (
                prob_1d_perc is not None
                and prob_2d_perc is not None
                and prob_3d_perc is not None
            ):
                lease_data = {
                    "lease": lease_id,
                    "user_id": data.get("user_id"),
                    "prob_1d_perc": prob_1d_perc,
                    "prob_2d_perc": prob_2d_perc,
                    "prob_3d_perc": prob_3d_perc,
                    "prob_days": 3,
                }

            # Add the lease if it was created in one of the specific cases. The email
            # gets an entry only then, so no entry has an empty list of leases.
            if lease_data:
                user_data_by_email.setdefault(email, []).append(lease_data)

        return user_data_by_email

    def __call__(self):
        try:
            results = []
            organized_user_data = self.organize_data_by_email_preference()

            if not organized_user_data:
                return results

            for user_email, leases_data in organized_user_data.items():
                first = leases_data[0]

                # Generate subject
                subject = self.notification_config.subject_template.format(
                    self.state, first.get("lease")
                )
                if len(leases_data) > 1:
                    subject += " and more"

                # Generate message based on probability days
                message = self._generate_message(first)
                if not message:
                    continue

                unsubscribe_link = self._generate_unsubscribe_link(
                    first.get("user_id"), user_email
                )
                content = (
                    message
                    + self.notification_config.notification_footer
                    + "<br><br>"
                    + unsubscribe_link
                )

                # Add to results if both subject and content are valid
                if subject and content:
                    results.append(
                        {
                            "email": user_email,
                            "subject": subject,
                            "content": content,
                            "user_id": first.get("user_id"),
                        }
                    )

            return results
        except Exception as e:
            logger.error(f"An error occurred in main: {e}")
            raise

    def _generate_message(self, lease_data):
        """Generate message content based on probability days."""

        def forecast(label, key):
            category = PROB_CATS.get(int(lease_data.get(key)))
            return f"{INDENT}<strong>{label}:</strong> {category}"

        lease = f"<strong>Lease:</strong> {lease_data.get('lease')}<br>"
        if lease_data.get("prob_days") == 1:  # FL
            template = self.notification_config.lease_template_today_only
            lines = [forecast("Today", "prob_1d_perc")]
        elif lease_data.get("prob_days") == 3:
            template = self.notification_config.lease_template
            lines = [
                forecast("Today", "prob_1d_perc"),
                forecast("Tomorrow", "prob_2d_perc"),
                forecast("In 2 days", "prob_3d_perc"),
            ]
        else:
            return ""
        return f"{template}<br><br>{lease}{'<br>'.join(lines)}\n"

    def _generate_unsubscribe_link(self, user_id, email):
        """
        Generate one-click unsubscribe link (handled by each state's web app
        /u/<token>).
        """
        base_url = self.notification_config.web_base_url
        try:
            token = generate_unsubscribe_token(
                user_id, email, self.notification_config.secret_key
            )
            unsubscribe_url = f"{base_url}/u/{token}"
            return (
                "To unsubscribe from these notifications, "
                f"<a href='{unsubscribe_url}'>Unsubscribe</a> or \n"
                f"visit <a href='{base_url}/preferences'>ShellCast Preferences</a>."
            )
        except Exception as e:
            logger.error(f"Error generating unsubscribe link for user {user_id}: {e}")
            return (
                "To unsubscribe from these notifications, visit "
                f"<a href='{base_url}/preferences'>ShellCast Preferences</a>."
            )


class GmailServices:
    def __init__(self, config: NotificationConfig):
        self.config = config
        logger.info("Initialized GmailServices")

    def get_authenticated_gmail_service(self):
        """
        Gmail API service with OAuth2 for a desktop app: load the saved token,
        refresh it if expired, or open the browser once for a new token, then save
        the token as plain JSON (gitignored).

        Returns:
            Gmail API service object
        """
        logger.info("Starting Gmail service authentication")
        creds = None
        if os.path.exists(self.config.token_file):
            try:
                creds = Credentials.from_authorized_user_file(
                    self.config.token_file, self.config.scopes
                )
                logger.info("Successfully loaded credentials from token file")
            except Exception as e:
                logger.error(f"Error reading token file: {e}")

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                logger.info("Refreshing expired credentials")
                creds.refresh(Request())
            else:
                logger.info("No valid credentials found, starting OAuth flow")
                flow = InstalledAppFlow.from_client_secrets_file(
                    self.config.gmail_api_credential_file, self.config.scopes
                )
                creds = flow.run_local_server(port=0)

            try:
                with open(self.config.token_file, "w", encoding="utf-8") as token:
                    token.write(creds.to_json())
                logger.info("Successfully saved new credentials")
            except Exception as e:
                logger.error(f"Error saving token file: {e}")
                raise

        try:
            service = build("gmail", "v1", credentials=creds)
            logger.info("Successfully built Gmail service")
            return service
        except HttpError as error:
            logger.error(f"An error occurred while building Gmail service: {error}")
            raise

    def gmail_send_message(self, service, to_addresses, subject, content):
        """Create and send an email message
        Args:
            service: Gmail API service instance
            to_addresses: List of email addresses to send to
            subject: Email subject
            content: Email content
        Returns: Message object, including message id
        """
        logger.info(
            f"Preparing to send email to {to_addresses} with subject: {subject}"
        )
        try:
            message = EmailMessage()
            message["To"] = to_addresses
            message["From"] = self.config.sender
            message["Subject"] = subject

            # Set both plain text and HTML content
            # Convert HTML to plain text for text version
            plain_text = re.sub(r"<[^>]+>", "", content)  # Remove HTML tags
            plain_text = plain_text.replace("&nbsp;", " ")  # Replace HTML entities

            message.set_content(plain_text)
            message.add_alternative(content, subtype="html")

            send_message = send_gmail_message(service, message)
            logger.info(f"Message sent successfully. Message Id: {send_message['id']}")
            return send_message

        except HttpError as error:
            logger.error(f"An error occurred while sending email: {error}")
            raise


class NotificationLogManager:
    def __init__(self, connection_string):
        self.logs = []
        self.connection_string = connection_string

    def add_log(
        self,
        user_id,
        address,
        notification_text,
        notification_type,
        send_success,
        response_text="",
    ):
        """Add a notification log to memory"""
        log = {
            "user_id": user_id,
            "address": address,
            "notification_text": notification_text,
            "notification_type": notification_type,
            "send_success": send_success,
            "response_text": response_text,
        }
        self.logs.append(log)

    def save_to_db(self):
        """Save all logs to database in batch"""
        if not self.logs:
            return

        try:
            engine = create_engine(self.connection_string)
            with engine.begin() as conn:
                # Convert logs to DataFrame
                df = pd.DataFrame(self.logs)
                # Save to database
                df.to_sql("notification_log", con=conn, if_exists="append", index=False)
            # Clear logs after successful save
            self.logs = []
        except Exception as e:
            logger.error(f"Error saving notification logs to database: {e}")
            raise


class EmailNotification:
    """Email notification configuration"""

    def __init__(
        self,
        dir_config: DirectoryConfig,
        notification_config: NotificationConfig,
        state: str,
        prob_only_today=False,
    ):
        self.dir_config = dir_config
        self.notification_config = notification_config
        self.state = state
        self.prob_only_today = prob_only_today
        self.log_manager = NotificationLogManager(self.dir_config.connect_str)
        logger.info(f"Initialized EmailNotification for state: {state}")

    def send(self):
        logger.info("[Send Notifications]")
        try:
            user_data = utils.execute_stored_procedure(
                self.dir_config.connect_str, self.notification_config.stored_procedure
            )
            logger.info(f"Retrieved {len(user_data)} users from database")

            logger.info("Filtering users based on preferences")
            filtered_data = filter_users_by_preferences(
                user_data, self.prob_only_today, self.state
            )

            if len(filtered_data) > 0:
                logger.info("Generating email content")
                content_generator_inst = NotificationEmailContentGenerator(
                    self.notification_config, self.state, filtered_data
                )
                contents = content_generator_inst()
                logger.info(f"Generated {len(contents)} email contents")

                logger.info("Setting up Gmail service")
                g_services = GmailServices(self.notification_config)
                service = g_services.get_authenticated_gmail_service()

                logger.info("Starting to send emails")
                for content in contents:
                    logger.debug(f"Sending email to {content['email']}")
                    try:
                        response = g_services.gmail_send_message(
                            service,
                            content["email"],
                            content["subject"],
                            content["content"],
                        )
                        # Log successful send
                        self.log_manager.add_log(
                            user_id=content["user_id"],
                            address=content["email"],
                            notification_text=content["content"],
                            notification_type="Email",
                            send_success=1,
                            response_text=str(response),
                        )
                    except Exception as e:
                        # Log failed send
                        self.log_manager.add_log(
                            user_id=content["user_id"],
                            address=content["email"],
                            notification_text=content["content"],
                            notification_type="Email",
                            send_success=0,
                            response_text=str(e),
                        )
                        logger.error(f"Failed to send email to {content['email']}: {e}")

                # Save all logs to database
                self.log_manager.save_to_db()
                logger.info("Email notification process completed successfully")
            else:
                logger.info("No notifications today")
            logger.info(utils.done_str)

        except Exception as e:
            logger.error(f"An error occurred during email notification process: {e}")
            raise


def send_user_notifications(
    dir_config, notification_config, state, prob_only_today=False
):
    """
    Send the users' email notifications when they are enabled for the state. A failure
    is logged and does not stop the run.
    Args:
        dir_config (DirectoryConfig): Directory and database configuration
        notification_config (NotificationConfig): Notification settings
        state (str): State abbreviation
        prob_only_today (bool): Only the day 1 probability exists (FL)
    """
    if not notification_config.notifications_enabled:
        logger.info(f"User notifications are disabled for {state} in configuration")
        return
    try:
        EmailNotification(
            dir_config, notification_config, state, prob_only_today=prob_only_today
        ).send()
    except Exception as e:
        logger.error(f"Failed to send email notification: {str(e)}")
