from dataclasses import dataclass
from datetime import datetime
from html import escape

from app.utils.datetime_utils import as_india_time


@dataclass(frozen=True, slots=True)
class EmailTemplate:
    subject: str
    text: str
    html: str


def _layout(subject: str, heading: str, content: str) -> str:
    # Inline styles and layout tables work in clients that strip stylesheets.
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(subject)}</title>
</head>
<body style="margin:0;background-color:#f3f6f9;color:#14293d;font-family:Arial,sans-serif">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="#f3f6f9">
    <tr><td align="center" style="padding:24px 12px">
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0"
        bgcolor="#ffffff" style="max-width:560px;border:1px solid #d9e4eb;border-radius:20px">
        <tr><td bgcolor="#14293d"
          style="padding:24px;border-top:5px solid #2cc7bd;border-radius:20px 20px 0 0">
          <p style="margin:0;color:#a9f0e5;font-size:16px;font-weight:bold">DevSafar</p>
          <h1 style="margin:12px 0 0;color:#ffffff;font-size:29px;line-height:1.2">
            {escape(heading)}
          </h1>
        </td></tr>
        <tr><td style="padding:24px;font-size:16px;line-height:1.6;overflow-wrap:anywhere">
          {content}
        </td></tr>
        <tr><td style="padding:16px 24px;border-top:1px solid #d9e4eb;color:#566a7c;font-size:13px">
          DevSafar &middot; Your AI travel planner
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""


def _format_ist(timestamp: datetime) -> str:
    return as_india_time(timestamp).strftime("%d %b %Y, %I:%M:%S %p IST")


def welcome_email(name: str, created_at: datetime) -> EmailTemplate:
    subject = "Welcome to DevSafar"
    heading = "Your next adventure starts here"
    intro = "Your DevSafar account is ready. Open DevSafar and tell us where you want to go."
    created = f"Account created on {_format_ist(created_at)}."
    planning = "Start with a destination, your dates, and your budget."
    retention = "Saved chats are available for up to 7 days from creation."
    text = (
        f"Hi {name},\n\n{intro}\n{created}\n\n{planning}\n{retention}\n\n"
        "Happy travels,\nThe DevSafar team"
    )
    content = f"""
      <p style="margin:0 0 12px;overflow-wrap:anywhere">Hi {escape(name)},</p>
      <p style="margin:0 0 8px">{intro}</p>
      <p style="margin:0 0 20px;color:#566a7c;font-size:14px">{escape(created)}</p>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="#e4f4f3"
        style="border-radius:12px">
        <tr><td style="padding:16px 18px">
          <p style="margin:0 0 6px;color:#06656f;font-weight:bold">Plan your first trip</p>
          <p style="margin:0">{planning}</p>
          <p style="margin:8px 0 0;color:#566a7c;font-size:14px">{retention}</p>
        </td></tr>
      </table>
      <p style="margin:20px 0 0">Happy travels,<br>The DevSafar team</p>"""
    return EmailTemplate(subject, text, _layout(subject, heading, content))


def password_reset_email(code: str, expires_at: datetime) -> EmailTemplate:
    subject = "Your DevSafar password reset code"
    heading = "Reset your password"
    instructions = "Enter this six-digit code on the DevSafar password recovery screen."
    expiration = _format_ist(expires_at)
    reminder = "Keep this code private. If you didn’t request a password reset, ignore this email."
    text = f"{instructions}\n\n{code}\nExpires {expiration}.\n\n{reminder}"
    content = f"""
      <p style="margin:0 0 20px">{instructions}</p>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="#e4f4f3"
        style="border-radius:12px">
        <tr><td align="center" style="padding:18px">
          <p style="margin:0;color:#06656f;font-size:14px;font-weight:bold">Your one-time code</p>
          <p style="margin:4px 0;font-family:Consolas,monospace;font-size:34px;font-weight:bold;
            letter-spacing:6px;color:#14293d">{escape(code)}</p>
          <p style="margin:0;color:#566a7c;font-size:14px">Expires {escape(expiration)}.</p>
        </td></tr>
      </table>
      <p style="margin:20px 0 0;color:#566a7c;font-size:14px">{reminder}</p>"""
    return EmailTemplate(subject, text, _layout(subject, heading, content))
