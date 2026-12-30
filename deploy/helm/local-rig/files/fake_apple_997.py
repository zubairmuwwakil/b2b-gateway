"""Fake Apple: answers every X12 interchange TELUS sends with a 997 acknowledgment.

Runs next to Apple's OpenAS2 and shares its spool folder:
  reads   inbox/TELUS/*    (what OpenAS2 received from TELUS)
  writes  outbox/TELUS/*   (OpenAS2 picks these up and sends them back to TELUS)

Test hooks, keyed on the purchase-order number (BEG03) of an 850:
  REJECT...  -> the 997 rejects that transaction set (AK5*R)
  NOACK...   -> no 997 is sent (lets the gateway's OVERDUE check fire)

Deliberately independent of the gateway's own X12 code, so it can't share its bugs.
"""
import itertools
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

SPOOL = Path(os.environ.get("SPOOL_DIR", "/spool"))
PARTNER = os.environ.get("PARTNER_AS2_ID", "TELUS")
DELAY = float(os.environ.get("ACK_DELAY_SECONDS", "2"))
INBOX, OUTBOX, DONE = SPOOL / "inbox" / PARTNER, SPOOL / "outbox" / PARTNER, SPOOL / "processed"
control_numbers = itertools.count(int(time.time()) % 900_000_000)


def log(msg):
    print(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} fake-apple: {msg}", flush=True)


def parse(raw: str):
    """Split an X12 interchange into segments (lists of elements)."""
    raw = raw.lstrip()
    if not raw.startswith("ISA") or len(raw) < 106:
        raise ValueError("not an X12 interchange (no ISA header)")
    elem, comp, term = raw[3], raw[104], raw[105]  # ISA is fixed-width: separators sit at fixed positions
    segs = [s.strip("\r\n") for s in raw.split(term)]
    return [s.split(elem) for s in segs if s], elem, comp, term


def build_997(segments, elem, comp, term):
    isa = segments[0]
    ctrl = next(control_numbers)
    now = datetime.now(timezone.utc)
    out = [[
        "ISA", "00", " " * 10, "00", " " * 10,
        isa[7], isa[8],                  # we (Apple) are now the sender...
        isa[5], isa[6],                  # ...and TELUS the receiver
        now.strftime("%y%m%d"), now.strftime("%H%M"),
        isa[11], isa[12], f"{ctrl:09d}", "0", isa[15], comp,
    ]]
    st_count = 0
    group, txns, decisions = None, [], []
    first_gs = None
    summary = []

    def close_group():
        nonlocal st_count
        if group is None:
            return
        st_count += 1
        st = f"{st_count:04d}"
        body = [["ST", "997", st], ["AK1", group[1], group[6]]]
        for (code, num), ok in zip(txns, decisions):
            body.append(["AK2", code, num])
            body.append(["AK5", "A"] if ok else ["AK5", "R", "5"])
        accepted = sum(decisions)
        status = "A" if accepted == len(decisions) else ("P" if accepted else "R")
        body.append(["AK9", status, str(len(txns)), str(len(txns)), str(accepted)])
        body.append(["SE", str(len(body) + 1), st])
        out.extend(body)
        summary.append(f"group {group[6]}: {status} ({accepted}/{len(txns)} accepted)")

    current_txn_ok = True
    for seg in segments[1:]:
        tag = seg[0]
        if tag == "GS":
            group, txns, decisions = seg, [], []
            first_gs = first_gs or seg
        elif tag == "ST":
            txns.append((seg[1], seg[2]))
            current_txn_ok = True
        elif tag == "BEG" and len(seg) > 3:
            po = seg[3].upper()
            if po.startswith("NOACK"):
                return None, f"PO {seg[3]} asks for no 997"
            current_txn_ok = not po.startswith("REJECT")
        elif tag == "SE":
            decisions.append(current_txn_ok)
        elif tag == "GE":
            close_group()
            group = None

    if first_gs is None:
        raise ValueError("no functional group (GS) found")
    out.insert(1, ["GS", "FA", first_gs[3], first_gs[2],   # application codes swapped too
                   now.strftime("%Y%m%d"), now.strftime("%H%M"), str(ctrl), "X", "004010"])
    out.append(["GE", str(st_count), str(ctrl)])
    out.append(["IEA", "1", f"{ctrl:09d}"])
    text = term.join(elem.join(s) for s in out) + term
    return text, f"997 #{ctrl} for ISA {isa[13]}: " + "; ".join(summary)


def handle(path: Path):
    segments, elem, comp, term = parse(path.read_text())
    text, note = build_997(segments, elem, comp, term)
    if text is not None:
        time.sleep(DELAY)
        tmp = OUTBOX / f".{path.name}.tmp"
        tmp.write_text(text)
        # Rename is atomic: OpenAS2's poller never sees a half-written file.
        tmp.rename(OUTBOX / f"997-{path.name}")
    log(f"{path.name}: {note}")


def main():
    for d in (INBOX, OUTBOX, DONE):
        d.mkdir(parents=True, exist_ok=True)
    log(f"watching {INBOX}")
    while True:
        for path in sorted(p for p in INBOX.iterdir() if p.is_file() and not p.name.startswith(".")):
            try:
                handle(path)
            except Exception as e:  # keep serving; a bad file shouldn't kill the bot
                log(f"{path.name}: could not acknowledge: {e}")
            shutil.move(str(path), DONE / path.name)
        time.sleep(1)


if __name__ == "__main__":
    main()
