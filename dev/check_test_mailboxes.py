#!/usr/bin/env python3
"""Check owned test mailboxes using verified TLS and IMAP EXAMINE only.

Credentials are supplied as private JSON via stdin (default) or a mode-0600
file. Output uses labels only. No mail is sent, fetched, marked, moved or deleted.
"""
import argparse
import imaplib
import json
import os
from pathlib import Path
import re
import socket
import ssl
import stat
import sys


class InvalidConfig(ValueError):
    pass


def validate_config(value):
    if not isinstance(value, dict) or set(value) != {"host", "port", "accounts"}:
        raise InvalidConfig()
    host, port, accounts = value["host"], value["port"], value["accounts"]
    if (not isinstance(host, str) or len(host) > 253
            or not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", host)
            or type(port) is not int or port != 993):
        raise InvalidConfig()
    if not isinstance(accounts, list) or not 1 <= len(accounts) <= 10:
        raise InvalidConfig()
    labels = set()
    usernames = set()
    for account in accounts:
        if not isinstance(account, dict) or set(account) != {"label", "username", "password"}:
            raise InvalidConfig()
        label, username, password = (account[k] for k in ("label", "username", "password"))
        if (not isinstance(label, str) or not re.fullmatch(r"mailbox-[1-9][0-9]?", label)
                or label in labels or not isinstance(username, str) or len(username) > 254
                or not re.fullmatch(r"[^\s@\r\n]+@[^\s@\r\n]+", username)
                or not isinstance(password, str) or not 1 <= len(password) <= 1024
                or any(c in password for c in "\r\n\x00")
                or username.lower() in usernames):
            raise InvalidConfig()
        labels.add(label)
        usernames.add(username.lower())
    return value


def read_config(filename):
    if filename == "-":
        raw = sys.stdin.buffer.read(65537)
    else:
        path = Path(filename)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise InvalidConfig()
        raw = path.read_bytes()
    if len(raw) > 65536:
        raise InvalidConfig()
    return validate_config(json.loads(raw))


def check_account(host, port, account, timeout=15):
    result = {"label": account["label"], "accessible": False}
    connection = None
    stage = "connect"
    try:
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        connection = imaplib.IMAP4_SSL(host=host, port=port, ssl_context=context, timeout=timeout)
        stage = "authenticate"
        status, _ = connection.login(account["username"], account["password"])
        if status != "OK":
            return dict(result, stage=stage, error="authentication_rejected")
        stage = "examine"
        status, data = connection.select("INBOX", readonly=True)
        if status != "OK":
            return dict(result, stage=stage, error="read_only_inbox_rejected")
        if (not isinstance(data, list) or len(data) != 1
                or not isinstance(data[0], bytes) or not data[0].isdigit()):
            return dict(result, stage=stage, error="unexpected_inbox_response")
        return dict(result, accessible=True, read_only=True, messages=int(data[0]),
                    tls=connection.sock.version())
    except ssl.SSLCertVerificationError:
        return dict(result, stage=stage, error="certificate_verification_failed")
    except ssl.SSLError:
        return dict(result, stage=stage, error="tls_failed")
    except (socket.timeout, TimeoutError):
        return dict(result, stage=stage, error="timeout")
    except socket.gaierror:
        return dict(result, stage=stage, error="dns_failed")
    except imaplib.IMAP4.error:
        return dict(result, stage=stage, error=(
            "authentication_rejected" if stage == "authenticate" else "imap_rejected"))
    except (OSError, UnicodeError, ValueError):
        return dict(result, stage=stage, error="connection_or_protocol_failed")
    except Exception:
        # Provider exception text may contain credentials. Never return it.
        return dict(result, stage=stage, error="unexpected_failure")
    finally:
        if connection is not None:
            try:
                connection.logout()
            except Exception:
                pass


def check_mailboxes(config):
    validate_config(config)  # Validate the entire request before any connection.
    return {"mode": "read-only IMAP over verified TLS",
            "accounts": [check_account(config["host"], config["port"], a)
                         for a in config["accounts"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="-", help="Private JSON file, or - for stdin")
    args = parser.parse_args()
    try:
        result = check_mailboxes(read_config(args.config))
    except Exception:
        print(json.dumps({"error": "invalid_or_unreadable_private_config"}))
        return 2
    print(json.dumps(result, indent=2))
    return 0 if all(a["accessible"] for a in result["accounts"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
