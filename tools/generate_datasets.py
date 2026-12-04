"""
Generate the Phase 5 forensic datasets (data/datasets/*.csv).

Deterministic: fixed seeds, standard library only, so running it again
reproduces the shipped files byte for byte. The datasets are fictional
but internally consistent with the case evidence (e.g. Case 001's 37
transfers totalling ₹4.82 crore and the 01:52 MFA reset). They also contain
realistic data-quality problems (duplicate ingestion, missing values,
mixed timestamp formats, inconsistent casing) for the Lab's cleaning tools.

Usage:  python tools/generate_datasets.py
"""

from __future__ import annotations

import csv
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "datasets"
ISO = "%Y-%m-%d %H:%M:%S"


def ts(dt: datetime, rnd: random.Random | None = None, messy: float = 0.0) -> str:
    """Timestamp string; with probability `messy` use an alternative format."""
    if rnd is not None and rnd.random() < messy:
        return dt.strftime(rnd.choice(["%d/%m/%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S"]))
    return dt.strftime(ISO)


def write(name: str, header: list, rows: list) -> None:
    with (OUT / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    print(f"{name}: {len(rows)} rows")


# =============================================================================
# CASE 001 — The Midnight Breach
# =============================================================================
EMPLOYEES = [  # account, department, workstation ip, home/vpn ip, shift
    ("a.menon", "treasury", "10.0.3.11", None, "day"), ("k.bhat", "treasury", "10.0.3.12", None, "day"),
    ("s.raman", "treasury", "10.0.3.14", None, "day"), ("r.iyer", "engineering", "10.0.5.21", "10.8.0.31", "day"),
    ("p.shah", "engineering", "10.0.5.22", "10.8.0.22", "day"), ("n.joshi", "engineering", "10.0.5.23", None, "day"),
    ("m.dsouza", "risk", "10.0.6.31", None, "day"), ("t.george", "risk", "10.0.6.32", None, "day"),
    ("v.nair", "support", "10.0.8.41", None, "day"), ("h.kapoor", "support", "10.0.8.42", None, "day"),
    ("j.thomas", "finance", "10.0.2.51", None, "day"), ("l.pinto", "finance", "10.0.2.52", None, "day"),
    ("lena.fischer", "operations", "10.0.7.88", None, "night"), ("shift.lead", "operations", "10.0.7.80", None, "night"),
    ("d.rao", "operations", "10.0.7.81", None, "night"), ("arjun.rao", "executive", "10.0.1.10", "49.205.18.77", "day"),
]
LOCATION = {"10.": "internal", "49.205.18.77": "Mysuru IN", "185.220.101.47": ""}
ATTACKER = "185.220.101.47"


def location_for(ip: str) -> str:
    if ip == ATTACKER:
        return "unknown"
    if ip.startswith("10.8."):
        return "vpn"
    if ip.startswith("10."):
        return "internal"
    return "Mysuru IN" if ip == "49.205.18.77" else "Bengaluru IN"


def case001_auth(rnd: random.Random) -> list:
    events = []

    def add(dt, user, event, ip, result, device="workstation"):
        events.append([dt, user, event, ip, location_for(ip), device, result])

    day0 = datetime(2026, 11, 13)
    # Previous night shift (13 Nov 00:00–06:00) — gives night staff a baseline.
    for user, _, ip, _, shift in EMPLOYEES:
        if shift == "night":
            start = day0 + timedelta(minutes=rnd.randint(5, 40))
            add(start, user, "login", ip, "success")
            add(start + timedelta(hours=5, minutes=rnd.randint(10, 50)), user, "logout", ip, "success")
    # Day shift 13 Nov 08:30–19:30 with a lunch re-login and a few typos.
    for user, _, ip, vpn, shift in EMPLOYEES:
        if shift != "day":
            continue
        start = day0 + timedelta(hours=8, minutes=rnd.randint(20, 75))
        if rnd.random() < 0.35:
            add(start - timedelta(seconds=rnd.randint(20, 90)), user, "login", ip, "failed")
        add(start, user, "login", ip, "success")
        back = day0 + timedelta(hours=13, minutes=rnd.randint(30, 59))
        add(back, user, "login", ip, "success")
        add(day0 + timedelta(hours=18, minutes=rnd.randint(0, 55)), user, "logout", ip, "success")
        if vpn and user != "arjun.rao":
            remote = day0 + timedelta(hours=21, minutes=rnd.randint(0, 50))
            add(remote, user, "login", vpn, "success", "laptop")
            add(remote + timedelta(minutes=rnd.randint(20, 70)), user, "logout", vpn, "success", "laptop")
    # Arjun works late from home on 13 Nov (his home IP is part of his baseline).
    add(day0 + timedelta(hours=22, minutes=14, seconds=5), "arjun.rao", "login", "49.205.18.77", "success", "laptop")
    add(day0 + timedelta(hours=22, minutes=51, seconds=40), "arjun.rao", "logout", "49.205.18.77", "success", "laptop")
    # Batch service account runs every two hours.
    for h in range(0, 24, 2):
        add(day0 + timedelta(hours=h, minutes=1, seconds=12), "svc_batch", "login", "10.0.4.21", "success", "server")
    # Benign new-IP login: p.shah from a new VPN address just after midnight.
    night = datetime(2026, 11, 14)
    add(night + timedelta(minutes=12, seconds=31), "p.shah", "login", "10.8.0.57", "success", "laptop")
    add(night + timedelta(minutes=48, seconds=2), "p.shah", "logout", "10.8.0.57", "success", "laptop")
    # Current night shift.
    add(night + timedelta(minutes=2, seconds=15), "shift.lead", "login", "10.0.7.80", "success")
    add(night + timedelta(minutes=9, seconds=44), "d.rao", "login", "10.0.7.81", "success")
    # Password spray from the exit node, 01:20–01:36, against 9 accounts.
    targets = ["a.menon", "k.bhat", "s.raman", "j.thomas", "l.pinto", "m.dsouza", "arjun.rao", "v.nair", "t.george"]
    t = night + timedelta(hours=1, minutes=20, seconds=4)
    for i in range(27):
        add(t, targets[i % len(targets)], "login", ATTACKER, "failed", "unknown")
        t += timedelta(seconds=rnd.randint(25, 45))
    # Canonical incident events (identical to case_001_auth_log.csv / the evidence file).
    add(night.replace(hour=1, minute=31, second=12), "svc_batch", "login", "10.0.4.21", "success", "server")
    add(night.replace(hour=1, minute=40, second=2), "s.okoro_ext", "login", "10.8.0.14", "success", "laptop")
    add(night.replace(hour=1, minute=44, second=3), "arjun.rao", "password_reset_email_opened", "49.205.18.77", "success", "phone")
    add(night.replace(hour=1, minute=52, second=40), "arjun.rao", "mfa_reset", ATTACKER, "approved", "unknown")
    add(night.replace(hour=2, minute=2, second=15), "lena.fischer", "login", "10.0.7.88", "success")
    add(night.replace(hour=2, minute=9, second=58), "arjun.rao", "login", ATTACKER, "success", "unknown")
    add(night.replace(hour=2, minute=10, second=41), "arjun.rao", "beneficiary_added", ATTACKER, "success", "unknown")
    add(night.replace(hour=2, minute=14, second=0), "arjun.rao", "batch_approved", ATTACKER, "success", "unknown")
    add(night.replace(hour=2, minute=20, second=33), "lena.fischer", "alert_raised", "10.0.7.88", "acknowledged")
    add(night.replace(hour=2, minute=27, second=9), "arjun.rao", "logout", ATTACKER, "success", "unknown")
    add(night.replace(hour=2, minute=31, second=50), "s.okoro_ext", "logout", "10.8.0.14", "success", "laptop")

    events.sort(key=lambda e: (e[0], e[1]))
    rows = []
    for i, (dt, user, event, ip, loc, device, result) in enumerate(events, start=1):
        # Data-quality problems typical of a SIEM export.
        u = user
        if rnd.random() < 0.05:
            u = rnd.choice([f" {user}", user.title(), f"{user} "])
        r = result.upper() if rnd.random() < 0.06 else result
        loc_out = "" if rnd.random() < 0.07 else loc
        rows.append([f"AUTH-{i:05d}", ts(dt, rnd, 0.08), u, event, ip, loc_out, device, r])
    # Double-ingested records (exact duplicates) scattered through the export.
    for idx in sorted(rnd.sample(range(len(rows)), 14)):
        rows.insert(idx + 1, list(rows[idx]))
    return rows


def case001_directory() -> list:
    rows = [[u, u.replace(".", " ").title(), dept, "employee", "ACTIVE", "", "staff"] for u, dept, *_ in EMPLOYEES]
    rows += [
        ["svc_batch", "Settlement batch service", "platform", "service", "ACTIVE", "", "batch-runners"],
        ["s.okoro_ext", "Sam Okoro", "security", "contractor", "ACTIVE", "2026-10-31", "settlement-approvers;vpn-contractors"],
        ["q.lim_ext", "Quinn Lim", "engineering", "contractor", "ACTIVE", "2027-03-31", "vpn-contractors"],
        ["b.adeyemi_ext", "Bola Adeyemi", "risk", "contractor", "DISABLED", "2026-09-30", "vpn-contractors"],
        ["f.costa_ext", "Fia Costa", "engineering", "contractor", "ACTIVE", "2026-12-31", "vpn-contractors"],
        ["e.watts_ext", "Ed Watts", "support", "contractor", "ACTIVE", "2027-01-15", ""],
    ]
    return rows


def case001_netflow(rnd: random.Random) -> list:
    flows = []
    profiles = {"10.8.0.31": "emp-riyer", "10.8.0.22": "emp-pshah", "10.8.0.57": "emp-pshah-home",
                "10.8.0.14": "ext-okoro", "10.8.0.40": "ext-qlim"}
    start = datetime(2026, 11, 13, 22, 0)
    hosts = [("gw.settlement", 443, "HTTPS"), ("mail.internal", 993, "IMAPS"), ("siem.internal", 514, "SYSLOG"),
             ("git.internal", 22, "SSH"), ("wiki.internal", 443, "HTTPS")]
    internal = ["10.0.7.88", "10.0.7.80", "10.0.7.81", "10.0.4.21", "10.0.5.22"]
    t = start
    while t < datetime(2026, 11, 14, 3, 0):
        src = rnd.choice(internal + ["10.8.0.31", "10.8.0.40"])
        host, port, proto = rnd.choice(hosts)
        out_b, in_b = rnd.randint(800, 9000), rnd.randint(2000, 60000)
        flows.append([t, src, host, port, proto, out_b, in_b, rnd.randint(1, 90), profiles.get(src, ""), "routine"])
        t += timedelta(seconds=rnd.randint(30, 95))
    # Password spray hitting the auth endpoint.
    t = datetime(2026, 11, 14, 1, 20, 4)
    for _ in range(27):
        flows.append([t, ATTACKER, "gw.auth", 443, "HTTPS", rnd.randint(600, 900), rnd.randint(300, 500), 1, "", "login attempt"])
        t += timedelta(seconds=rnd.randint(25, 45))
    # Contractor tunnel, staging and the attacker session (matches the evidence capture).
    d = datetime(2026, 11, 14)
    flows += [
        [d.replace(hour=1, minute=40, second=2), "10.8.0.14", "gw.vpn", 1194, "OPENVPN", 4200, 3900, 12, "ext-okoro", "vpn auth"],
        [d.replace(hour=1, minute=58, second=12), "10.8.0.14", "gw.settlement", 443, "TLS", 6100, 5200, 340, "ext-okoro", "tunnel up · cert CN=ext-okoro"],
        [d.replace(hour=2, minute=3, second=40), "10.8.0.14", "gw.settlement", 443, "HTTPS", 14336, 2210, 41, "ext-okoro", "session staging"],
        [d.replace(hour=2, minute=9, second=58), ATTACKER, "gw.settlement", 443, "HTTPS", 3100, 18800, 6, "", "CFO login"],
        [d.replace(hour=2, minute=10, second=41), ATTACKER, "gw.settlement", 443, "HTTPS", 98400, 7400, 199, "", "POST /beneficiaries x37"],
        [d.replace(hour=2, minute=14, second=0), ATTACKER, "gw.settlement", 443, "HTTPS", 12800, 4100, 8, "", "approve batch SB-7731"],
        [d.replace(hour=2, minute=27, second=9), ATTACKER, "gw.settlement", 443, "HTTPS", 900, 400, 1, "", "logout"],
    ]
    flows.sort(key=lambda f: (f[0], f[1]))
    return [[f"FLOW-{i:05d}", ts(f[0])] + f[1:] for i, f in enumerate(flows, start=1)]


def case001_transfers(rnd: random.Random) -> list:
    rows = []
    banks = ["MKBN0004411", "DCCB0000213", "PRNB0007781", "TRVB0001290", "KSCB0000932", "UNVB0003410"]
    approvers = ["a.menon", "k.bhat", "s.raman"]
    names = ["A. Varma", "B. Kulkarni", "C. Fernandes", "D. Hegde", "E. Mathew", "F. Qureshi", "G. Reddy", "H. Bose",
             "I. Chandra", "J. Paul", "K. Murthy", "L. Sen", "M. Ali", "N. Kamath", "O. Das", "P. Gill"]
    n = 0
    # A week of routine settlements (7–13 Nov, office hours).
    for day in range(7, 14):
        for _ in range(rnd.randint(26, 34)):
            n += 1
            dt = datetime(2026, 11, day, rnd.randint(9, 17), rnd.randint(0, 59), rnd.randint(0, 59))
            added = dt - timedelta(days=rnd.randint(3, 240), hours=rnd.randint(0, 12))
            amount = int(round(rnd.lognormvariate(12.1, 0.7), -1))
            rows.append([dt, f"SB-{7000 + day * 10 + rnd.randint(0, 3)}", rnd.choice(names), added, rnd.choice(banks),
                         amount, rnd.choice(approvers), f"10.0.3.{rnd.choice([11, 12, 14])}"])
    # Night payroll run by the batch service (legitimate).
    for i in range(6):
        dt = datetime(2026, 11, 14, 1, 33, 5) + timedelta(seconds=37 * i)
        rows.append([dt, "SB-7729", rnd.choice(names), dt - timedelta(days=rnd.randint(30, 300)), rnd.choice(banks),
                     int(round(rnd.uniform(28000, 64000), -1)), "svc_batch", "10.0.4.21"])
    # The fraudulent batch SB-7731: first 8 rows identical to the vault table evidence.
    fixed = [("R. Kumar", 1302700), ("M. D'Souza", 1298450), ("A. Nair", 1304100), ("P. Shetty", 1300900),
             ("K. Gowda", 1301250), ("S. Iyer", 1299800), ("V. Rao", 1303600), ("N. Pillai", 1302050)]
    extra_names = ["T. Menon", "U. Bhat", "W. Lobo", "X. Prabhu", "Y. Naik", "Z. Pai", "R. Shenoy", "S. Kini", "T. Acharya",
                   "U. Salian", "V. Poojary", "W. Rai", "X. Alva", "Y. Hegde", "Z. Kotian", "R. Suvarna", "S. Amin",
                   "T. Karkera", "U. Bangera", "V. Kundar", "W. Moily", "X. Sapalya", "Y. Bhandary", "Z. Ullal",
                   "R. Mendon", "S. Tingalaya", "T. Ballal", "U. Shriyan", "V. Kanchan"]
    remaining_total = 48_200_000 - sum(a for _, a in fixed)
    while True:  # deterministic redraw until the batch total is exactly ₹4.82 crore with every amount < ₹13.05 lakh
        amounts = [rnd.randint(1_301_000, 1_304_900) for _ in range(28)]
        last = remaining_total - sum(amounts)
        if 1_296_000 <= last <= 1_304_900:
            amounts.append(last)
            break
    batch = fixed + list(zip(extra_names, amounts))
    start = datetime(2026, 11, 14, 2, 14, 2)
    added_start = datetime(2026, 11, 14, 2, 10, 41)
    fraud_rows = []
    for i, (name, amount) in enumerate(batch):
        dt = start + timedelta(seconds=i // 2)
        added = added_start + timedelta(seconds=5 * i)
        fraud_rows.append([dt, "SB-7731", name, added, "SHCB0000412", amount, "arjun.rao", ATTACKER])
    rows += fraud_rows
    rows.sort(key=lambda r: (r[0], r[2]))
    out = [[f"TX-{i:05d}", ts(r[0], rnd, 0.04), r[1], r[2], ts(r[3]), r[4], r[5], r[6], r[7]] for i, r in enumerate(rows, start=1)]
    # Export glitch: three fraudulent rows exported twice.
    fraud_idx = [i for i, r in enumerate(out) if r[2] == "SB-7731"]
    for idx in sorted((fraud_idx[3], fraud_idx[17], fraud_idx[30]), reverse=True):
        out.insert(idx + 1, list(out[idx]))
    return out


# =============================================================================
# CASE 002 — The Phantom Transaction
# =============================================================================
def case002_refunds(rnd: random.Random) -> list:
    rows = []
    merchants = ["M-1042", "M-1077", "M-1103", "M-1188", "M-1201", "M-1254", "M-1302"]
    t = datetime(2026, 11, 21, 6, 0)
    for i in range(560):
        t += timedelta(seconds=rnd.randint(150, 420))
        order = f"ORD-{rnd.randint(100000, 999999)}" if rnd.random() > 0.01 else ""
        rows.append([t, rnd.choice(merchants), "/v1/refunds", rnd.choice(["tk_live_91c", "tk_live_3fe", "tk_live_a20"]),
                     order, int(round(rnd.lognormvariate(6.9, 0.8))), f"C-{rnd.randint(10000, 99999)}"])
    while True:  # deterministic redraw until the 214 debug refunds total exactly ₹1.30 crore
        amounts = [rnd.randint(45_000, 75_000) for _ in range(213)]
        last = 13_000_000 - sum(amounts)
        if 45_000 <= last <= 75_000:
            amounts.append(last)
            break
    t = datetime(2026, 11, 21, 23, 2, 0)
    for amount in amounts:
        t += timedelta(seconds=rnd.randint(200, 900))
        rows.append([t, rnd.choice(merchants[:3]), "/v1/refunds/_debug", "tk_test_77a", "", amount, f"C-{rnd.randint(10000, 99999)}"])
    rows.sort(key=lambda r: r[0])
    out = [[f"RF-{i:05d}", ts(r[0], rnd, 0.03)] + r[1:] for i, r in enumerate(rows, start=1)]
    for idx in sorted(rnd.sample(range(len(out)), 6), reverse=True):
        out.insert(idx + 1, list(out[idx]))
    return out


# =============================================================================
# CASE 003 — The 11:47 Mystery
# =============================================================================
def case003_ehr(rnd: random.Random) -> list:
    rows = []
    skew = timedelta(seconds=132)
    staff = [("n.varma", "THEATRE-3"), ("a.thomas", "WARD-2"), ("r.kurian", "WARD-5"), ("s.pillai", "PHARM-1"), ("o.pereira", "IT-04")]
    for day in range(24, 31):
        base = datetime(2026, 11, day)
        for _ in range(rnd.randint(18, 26)):
            acct, ws = rnd.choice(staff[:4])
            server = base + timedelta(hours=rnd.randint(8, 19), minutes=rnd.randint(0, 59), seconds=rnd.randint(0, 59))
            rows.append([server, server - skew, acct, ws, rnd.choice(["view", "view", "update"]), f"PT-{rnd.randint(1000, 1999)}"])
        # The nightly 23:47 edits, made under Dr. Varma's account from the IT office.
        server = base + timedelta(hours=23, minutes=47, seconds=rnd.randint(1, 20))
        for k in range(rnd.randint(3, 5)):
            rows.append([server + timedelta(seconds=4 * k), server + timedelta(seconds=4 * k) - skew, "n.varma", "IT-04",
                         "update", f"PT-{rnd.randint(1000, 1999)}"])
    rows.sort(key=lambda r: r[0])
    return [[f"EHR-{i:05d}", ts(r[0]), ts(r[1])] + r[2:] for i, r in enumerate(rows, start=1)]


def case003_theatre() -> list:
    return [[f"2026-11-{d}", "n.varma", f"2026-11-{d} 22:50:00", f"2026-11-{d + 1 if d < 30 else 30} 00:40:00", "THEATRE-3"]
            for d in range(24, 31)]


def case003_mail(rnd: random.Random) -> list:
    rows = []
    for day in range(24, 31):
        t = datetime(2026, 11, day, 23, 47, 30)
        rows.append([ts(t), "ehr-notify@staurelia.example", "n.varma@staurelia.example", "Record change summary", "IT-04"])
        t2 = datetime(2026, 11, day, rnd.randint(9, 17), rnd.randint(0, 59))
        rows.append([ts(t2), "pharmacy@staurelia.example", "n.varma@staurelia.example", "Dispensing report", "PHARM-1"])
    rows.sort(key=lambda r: r[0])
    return [[f"MAIL-{i:04d}"] + r for i, r in enumerate(rows, start=1)]


# =============================================================================
# CASE 004 — The Broken System
# =============================================================================
def case004_syslog(rnd: random.Random) -> list:
    rows = []
    controllers = [f"JN-{n:02d}" for n in range(1, 49)]
    t = datetime(2026, 12, 8, 16, 30)
    while t < datetime(2026, 12, 8, 17, 50):
        c = rnd.choice(controllers)
        rows.append([t, c, "INFO", rnd.choice(["scheduler", "phase-timer", "detector"]), "cycle ok", "4.2.1", "system"])
        t += timedelta(seconds=rnd.randint(20, 60))
    push = datetime(2026, 12, 8, 17, 52, 3)
    for i, c in enumerate(controllers):
        rows.append([push + timedelta(seconds=2 * i), c, "NOTICE", "updater", "firmware update applied", "4.2.1-k", "svc_tomas"])
    rows.append([push + timedelta(minutes=3, seconds=11), "JN-14", "ERROR", "phase-timer", "timing table checksum mismatch", "4.2.1-k", "system"])
    resets = sorted(rnd.sample(controllers, 41))
    for i, c in enumerate(resets):
        rows.append([push + timedelta(minutes=6, seconds=7 * i), c, "WARN", "watchdog", "WATCHDOG_RESET", "4.2.1-k", "system"])
    red = datetime(2026, 12, 8, 18, 5, 0)
    for i, c in enumerate(controllers):
        rows.append([red + timedelta(seconds=i), c, "CRIT", "signal-head", "ALL RED latched", "4.2.1-k", "system"])
    rows.append([datetime(2026, 12, 8, 18, 6, 30), "JN-01", "CRIT", "console", "ransom banner displayed", "4.2.1-k", "system"])
    rows.sort(key=lambda r: (r[0], r[1]))
    return [[f"SYS-{i:05d}", ts(r[0])] + r[1:] for i, r in enumerate(rows, start=1)]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    write("case_001_auth_gateway.csv", ["event_id", "timestamp", "user", "event", "source_ip", "location", "device", "result"],
          case001_auth(random.Random(4041)))
    write("case_001_directory.csv", ["account", "owner", "department", "employment_type", "status", "contract_end", "groups"],
          case001_directory())
    write("case_001_netflow.csv", ["flow_id", "timestamp", "src_ip", "dst_host", "dst_port", "protocol", "bytes_out",
                                   "bytes_in", "duration_s", "vpn_profile", "detail"], case001_netflow(random.Random(4042)))
    write("case_001_transfers.csv", ["transfer_id", "timestamp", "batch_id", "beneficiary", "beneficiary_added_at", "ifsc",
                                     "amount_inr", "approved_by", "session_ip"], case001_transfers(random.Random(4043)))
    write("case_002_refunds.csv", ["refund_id", "timestamp", "merchant_id", "route", "token", "order_id", "amount_inr",
                                   "customer_id"], case002_refunds(random.Random(4044)))
    write("case_003_ehr_access.csv", ["access_id", "server_time", "ntp_time", "account", "workstation", "action", "record_id"],
          case003_ehr(random.Random(4045)))
    write("case_003_theatre_schedule.csv", ["date", "surgeon", "start", "end", "theatre"], case003_theatre())
    write("case_003_mail_log.csv", ["mail_id", "timestamp", "sender", "recipient", "subject", "client"], case003_mail(random.Random(4046)))
    write("case_004_controller_syslog.csv", ["log_id", "timestamp", "controller_id", "level", "component", "message",
                                             "firmware", "actor"], case004_syslog(random.Random(4047)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
