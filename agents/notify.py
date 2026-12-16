"""Notifier: tell a human when a report needs them. The AI never acts; people must hear about it.

A notifier has one method: send(subject, body). Channels:
  FileNotifier     append to a log file (always works; the default fallback)
  WebhookNotifier  POST JSON to a URL (Slack/Teams incoming webhook or any HTTP endpoint)
  EmailNotifier    SMTP mail
  MultiNotifier    try every channel; one failing channel never blocks the others
URLs/passwords come from the environment or .env, never from code. Transports are injectable for tests.
"""
import json
import smtplib
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Callable

from agents.report import Report


class FileNotifier:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def send(self, subject: str, body: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            f.write(f"[{datetime.now(timezone.utc).isoformat()}] {subject}\n{body}\n\n")


class WebhookNotifier:
    def __init__(self, url: str, post: Callable[[str, bytes], None] | None = None, timeout: float = 10.0):
        self.url, self.timeout = url, timeout
        self._post = post or self._real_post

    def _real_post(self, url: str, data: bytes) -> None:
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json",
                                                              "User-Agent": "factory-infra-ai"})
        urllib.request.urlopen(req, timeout=self.timeout).read()

    def send(self, subject: str, body: str) -> None:
        self._post(self.url, json.dumps({"text": f"{subject}\n{body}"}).encode())


class EmailNotifier:
    def __init__(self, host: str, sender: str, to: list[str], port: int = 587, user: str = "", password: str = "",
                 smtp_factory: Callable = smtplib.SMTP):
        self.host, self.port, self.sender, self.to = host, port, sender, to
        self.user, self.password, self._smtp = user, password, smtp_factory

    def send(self, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = subject, self.sender, ", ".join(self.to)
        msg.set_content(body)
        with self._smtp(self.host, self.port) as smtp:
            if self.user:
                smtp.starttls()
                smtp.login(self.user, self.password)
            smtp.send_message(msg)


class MultiNotifier:
    def __init__(self, channels: list):
        self.channels = channels
        self.errors: list[str] = []

    def send(self, subject: str, body: str) -> None:
        for ch in self.channels:
            try:
                ch.send(subject, body)
            except Exception as e:      # one broken channel must not hide the alert from the others
                self.errors.append(f"{type(ch).__name__}: {e}")


def notifier_from_env(env: dict, fallback_file: str | Path = "data/notifications.log") -> MultiNotifier:
    channels = [FileNotifier(fallback_file)]
    if env.get("NOTIFY_WEBHOOK_URL"):
        channels.append(WebhookNotifier(env["NOTIFY_WEBHOOK_URL"]))
    if env.get("NOTIFY_SMTP_HOST") and env.get("NOTIFY_EMAIL_TO"):
        channels.append(EmailNotifier(env["NOTIFY_SMTP_HOST"], env.get("NOTIFY_EMAIL_FROM", "factory-ai@localhost"),
                                      [a.strip() for a in env["NOTIFY_EMAIL_TO"].split(",")],
                                      user=env.get("NOTIFY_SMTP_USER", ""), password=env.get("NOTIFY_SMTP_PASSWORD", "")))
    return MultiNotifier(channels)


def report_message(report: Report, reason: str = "") -> tuple[str, str]:
    subject = f"[{report.system.upper()}] {report.problem} - {report.location}" + (f" ({reason})" if reason else "")
    steps = "\n".join(f"  {i}. {s}" for i, s in enumerate(report.recommended_steps, 1))
    body = (f"Root cause: {report.root_cause}\nSteps (need your approval):\n{steps}\n"
            f"Evidence: {report.evidence}\n" + ("".join(f"WARNING: {w}\n" for w in report.warnings)))
    return subject, body
