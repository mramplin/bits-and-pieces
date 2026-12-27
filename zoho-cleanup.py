import imaplib
import json
import os
import re
from datetime import datetime, timedelta

DRY_RUN = os.environ.get("DRY_RUN", "true").lower() != "false"
YEARS_DEFAULT = 2
YEARS_EXTENDED = 5
KEEP_FOREVER = "KeepForever"
KEEP_EXTENDED = "KeepFor5Years"
SKIP_FOLDERS = {"trash", "spam", "junk", "drafts", "templates", "outbox"}

LIST_RE = re.compile(r'\((?P<flags>.*?)\) "(?P<delim>.*)" (?P<name>.*)')


def cutoff(years):
    date = datetime.now() - timedelta(days=int(365.25 * years))
    return date.strftime("%d-%b-%Y")


def list_folders(imap):
    status, data = imap.list()
    folders = []
    for raw in data:
        if not raw:
            continue
        m = LIST_RE.match(raw.decode())
        if not m:
            continue
        name = m.group("name").strip().strip('"')
        folders.append((name, m.group("delim"), m.group("flags")))
    return folders


def process_account(acct):
    print(f"=== {acct['user']} ===")
    imap = imaplib.IMAP4_SSL(acct["host"])
    imap.login(acct["user"], acct["password"])

    folders = list_folders(imap)
    trash = next((n for n, d, f in folders if "\\Trash" in f), "Trash")

    for name, delim, flags in folders:
        if "\\Noselect" in flags:
            continue
        parts = [p.lower() for p in name.split(delim)] if delim != "NIL" else [name.lower()]
        if KEEP_FOREVER.lower() in parts:
            print(f"[{name}] protected, skipping")
            continue
        if parts[0] in SKIP_FOLDERS or "\\Trash" in flags or "\\Junk" in flags or "\\Drafts" in flags:
            continue

        years = YEARS_EXTENDED if KEEP_EXTENDED.lower() in parts else YEARS_DEFAULT
        before = cutoff(years)

        status, _ = imap.select(f'"{name}"')
        if status != "OK":
            print(f"[{name}] could not open, skipping")
            continue

        status, data = imap.uid("SEARCH", None, f"BEFORE {before}")
        uids = data[0].split() if status == "OK" and data[0] else []
        print(f"[{name}] {len(uids)} messages older than {years} years (before {before})")

        if not uids or DRY_RUN:
            continue

        for i in range(0, len(uids), 200):
            batch = b",".join(uids[i:i + 200]).decode()
            status, _ = imap.uid("COPY", batch, f'"{trash}"')
            if status != "OK":
                print(f"[{name}] copy to trash failed, not deleting this batch")
                continue
            imap.uid("STORE", batch, "+FLAGS", "(\\Deleted)")
        imap.expunge()

    imap.logout()


if __name__ == "__main__":
    print(f"DRY RUN: {DRY_RUN}")
    process_account(json.loads(os.environ["ACCOUNT_JSON"]))
