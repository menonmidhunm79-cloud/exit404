"""
Analysis engine — reusable, deterministic forensic analysis on Pandas/NumPy.

Every function takes DataFrames (usually cleaned by engines.datasets.clean)
and returns new DataFrames or plain dicts computed from that data. Nothing
here is hard-coded to a case: case-specific choices (which columns, which
values count as "failed", the baseline period…) arrive as parameters from
the case's analysis file.

No Streamlit import.
"""

from __future__ import annotations

import ipaddress
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

import numpy as np
import pandas as pd

FILTER_OPS = ("eq", "ne", "in", "not_in", "contains", "gte", "lte", "gt", "lt", "between", "isnull", "notnull")


# ============================================================================ filtering
def apply_filters(frame: pd.DataFrame, filters: Optional[Sequence[Mapping[str, Any]]]) -> pd.DataFrame:
    """Filters: [{"column", "op", "value"}] combined with AND. Unknown columns raise KeyError."""
    mask = pd.Series(True, index=frame.index)
    for f in filters or []:
        col, op, value = f["column"], f.get("op", "eq"), f.get("value")
        if col not in frame.columns:
            raise KeyError(f"Unknown column '{col}'")
        if op not in FILTER_OPS:
            raise ValueError(f"Unknown filter op '{op}'")
        s = frame[col]
        if pd.api.types.is_datetime64_any_dtype(s) and isinstance(value, (str, list)):
            value = [pd.Timestamp(v) for v in value] if isinstance(value, list) else pd.Timestamp(value)
        if op == "eq":
            m = s == value
        elif op == "ne":
            m = s != value
        elif op == "in":
            m = s.isin(list(value))
        elif op == "not_in":
            m = ~s.isin(list(value))
        elif op == "contains":
            m = s.astype(str).str.contains(str(value), case=False, regex=False, na=False)
        elif op == "gte":
            m = s >= value
        elif op == "lte":
            m = s <= value
        elif op == "gt":
            m = s > value
        elif op == "lt":
            m = s < value
        elif op == "between":
            m = (s >= value[0]) & (s <= value[1])
        elif op == "isnull":
            m = s.isna()
        else:
            m = s.notna()
        mask &= m.fillna(False).astype(bool)
    return frame.loc[mask]


def search(frame: pd.DataFrame, text: str) -> pd.DataFrame:
    """Case-insensitive substring search across all columns."""
    text = (text or "").strip().lower()
    if not text:
        return frame
    hay = frame.astype(str).apply(lambda col: col.str.lower())
    mask = hay.apply(lambda col: col.str.contains(text, regex=False, na=False)).any(axis=1)
    return frame.loc[mask]


def sort(frame: pd.DataFrame, column: Optional[str], ascending: bool = True) -> pd.DataFrame:
    if not column or column not in frame.columns:
        return frame
    return frame.sort_values(column, ascending=ascending, kind="mergesort", na_position="last")


# ============================================================================ statistics
def describe_numeric(series: pd.Series) -> Dict[str, Any]:
    values = pd.to_numeric(series, errors="coerce").dropna().to_numpy(dtype=float)
    if values.size == 0:
        return {"count": 0}
    q1, median, q3 = np.percentile(values, [25, 50, 75])
    std = float(values.std(ddof=1)) if values.size > 1 else 0.0
    skew = float(((values - values.mean()) ** 3).mean() / (values.std(ddof=0) ** 3)) if values.std(ddof=0) else 0.0
    return {"count": int(values.size), "mean": float(values.mean()), "std": std, "min": float(values.min()),
            "q1": float(q1), "median": float(median), "q3": float(q3), "max": float(values.max()),
            "iqr": float(q3 - q1), "sum": float(values.sum()), "skew": skew}


def frequency(frame: pd.DataFrame, column: str, top: Optional[int] = None) -> pd.DataFrame:
    counts = frame[column].fillna("(missing)").astype(str).value_counts()
    out = pd.DataFrame({"value": counts.index, "count": counts.values.astype(int)})
    out = out.sort_values(["count", "value"], ascending=[False, True], kind="mergesort").reset_index(drop=True)
    out["share_pct"] = np.round(out["count"] * 100.0 / max(int(out["count"].sum()), 1), 2)
    return out.head(top) if top else out


def correlation(frame: pd.DataFrame, columns: Optional[List[str]] = None) -> pd.DataFrame:
    numeric = frame[columns] if columns else frame.select_dtypes(include=[np.number])
    numeric = numeric.apply(pd.to_numeric, errors="coerce")
    numeric = numeric.loc[:, numeric.std(ddof=0).fillna(0) > 0]
    return numeric.corr(method="pearson").round(4) if numeric.shape[1] >= 2 else pd.DataFrame()


def hourly_counts(frame: pd.DataFrame, time_column: str, by: Optional[str] = None) -> pd.DataFrame:
    hours = frame[time_column].dt.hour
    if by:
        table = pd.crosstab(hours, frame[by].fillna("(missing)"))
    else:
        table = hours.value_counts().to_frame("count")
    return table.reindex(range(24), fill_value=0)


# ============================================================================ IPs
def is_private_ip(value: Any) -> bool:
    """True for internal / non-routable addresses (RFC 1918, loopback, VPN pools…); False for public ones."""
    try:
        return not ipaddress.ip_address(str(value)).is_global
    except ValueError:
        return False


def ip_analysis(frame: pd.DataFrame, ip_col: str, user_col: Optional[str] = None,
                result_col: Optional[str] = None, fail_values: Iterable[str] = ()) -> pd.DataFrame:
    """Per-IP activity: events, distinct users, failures, failure rate, first/last seen, private/public."""
    fails = set(fail_values)
    rows = []
    for ip, group in frame.groupby(ip_col, sort=True):
        failed = int(group[result_col].isin(fails).sum()) if result_col else 0
        rows.append({"ip": ip, "events": int(len(group)),
                     "users": int(group[user_col].nunique()) if user_col else 0,
                     "failed": failed, "failure_rate": round(failed / len(group), 4),
                     "scope": "private" if is_private_ip(ip) else "public"})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    time_cols = [c for c in frame.columns if pd.api.types.is_datetime64_any_dtype(frame[c])]
    if time_cols:
        span = frame.groupby(ip_col)[time_cols[0]].agg(["min", "max"])
        out["first_seen"] = out["ip"].map(span["min"])
        out["last_seen"] = out["ip"].map(span["max"])
    return out.sort_values(["failed", "events", "ip"], ascending=[False, False, True], kind="mergesort").reset_index(drop=True)


# ============================================================================ logins
def login_anomalies(frame: pd.DataFrame, *, time_col: str, user_col: str, ip_col: str, event_col: str,
                    result_col: str, login_values: Iterable[str] = ("login",), success_values: Iterable[str] = ("success",),
                    fail_values: Iterable[str] = ("failed",), baseline_end: Optional[str] = None,
                    burst_window_min: int = 15, burst_threshold: int = 5, service_prefixes: Iterable[str] = ("svc_",),
                    business_hours: Sequence[int] = (7, 21)) -> pd.DataFrame:
    """
    Flag suspicious authentication activity. A row can carry several flags:
      new_ip          successful login from an IP never used by that user before `baseline_end`
      public_ip       successful login from a public (non-private) address
      off_hours       successful login outside business hours (service accounts excluded)
      failed_burst    failed login from an IP with >= threshold failures within the window
      mfa_then_login  first successful login within 60 min after an MFA reset, from a new IP
    """
    logins = frame[event_col].isin(list(login_values))
    success = frame[result_col].isin(list(success_values))
    failed = frame[result_col].isin(list(fail_values))
    flags: Dict[Any, List[str]] = {i: [] for i in frame.index}
    cutoff = pd.Timestamp(baseline_end) if baseline_end else frame[time_col].min()
    baseline = frame[(frame[time_col] < cutoff) & logins & success]
    known = baseline.groupby(user_col)[ip_col].apply(set).to_dict()
    svc = tuple(service_prefixes)

    for i, row in frame[logins & success & (frame[time_col] >= cutoff)].iterrows():
        if row[ip_col] not in known.get(row[user_col], set()):
            flags[i].append("new_ip")
    for i, row in frame[logins & success].iterrows():
        if not is_private_ip(row[ip_col]):
            flags[i].append("public_ip")
        hour = row[time_col].hour
        if not str(row[user_col]).startswith(svc) and not (business_hours[0] <= hour < business_hours[1]):
            flags[i].append("off_hours")
    window = pd.Timedelta(minutes=burst_window_min)
    fails = frame[failed & logins].sort_values(time_col, kind="mergesort")
    for ip, group in fails.groupby(ip_col):
        times = group[time_col].to_numpy()
        for pos, idx in enumerate(group.index):
            in_window = ((times >= times[pos] - window.to_timedelta64()) & (times <= times[pos] + window.to_timedelta64())).sum()
            if in_window >= burst_threshold:
                flags[idx].append("failed_burst")
    resets = frame[frame[event_col] == "mfa_reset"]
    for _, reset in resets.iterrows():
        after = frame[(frame[user_col] == reset[user_col]) & logins & success & (frame[time_col] > reset[time_col])
                      & (frame[time_col] <= reset[time_col] + pd.Timedelta(minutes=60))]
        for i, row in after.iterrows():
            if row[ip_col] not in known.get(row[user_col], set()):
                flags[i].append("mfa_then_login")
                break
    out = frame.copy()
    out["flags"] = [",".join(flags[i]) for i in out.index]
    out["risk"] = [len(flags[i]) for i in out.index]
    return out[out["risk"] > 0].sort_values([time_col], kind="mergesort")


# ============================================================================ transactions
def transaction_anomalies(frame: pd.DataFrame, *, amount_col: str, time_col: str,
                          added_col: Optional[str] = None, bank_col: Optional[str] = None,
                          recent_minutes: int = 60, robust_z: float = 3.5, structuring_limit: Optional[float] = None,
                          structuring_band: float = 0.02, concentration_share: float = 0.5,
                          window_col: Optional[str] = None) -> pd.DataFrame:
    """
    Score every transaction. Flags:
      outlier_amount    robust z-score (median/MAD) above `robust_z`
      new_beneficiary   beneficiary added less than `recent_minutes` before the transfer
      structuring       amount within `structuring_band` below `structuring_limit`
      bank_concentration  bank receives >= `concentration_share` of transfers in the same group (window_col)
      off_hours         outside 07:00–21:00
    """
    out = frame.copy()
    amounts = pd.to_numeric(out[amount_col], errors="coerce").astype(float)
    median = float(np.nanmedian(amounts))
    mad = float(np.nanmedian(np.abs(amounts - median))) or 1.0
    out["robust_z"] = np.round(0.6745 * (amounts - median) / mad, 3)
    flags = [[] for _ in range(len(out))]
    for pos, z in enumerate(out["robust_z"].to_numpy()):
        if abs(z) > robust_z:
            flags[pos].append("outlier_amount")
    if added_col:
        minutes = (out[time_col] - out[added_col]).dt.total_seconds() / 60.0
        out["minutes_since_added"] = np.round(minutes, 2)
        for pos, m in enumerate(minutes.to_numpy()):
            if not np.isnan(m) and m < recent_minutes:
                flags[pos].append("new_beneficiary")
    if structuring_limit:
        lower = structuring_limit * (1 - structuring_band)
        for pos, a in enumerate(amounts.to_numpy()):
            if lower <= a < structuring_limit:
                flags[pos].append("structuring")
    if bank_col and window_col:
        share = out.groupby([window_col, bank_col])[bank_col].transform("size") / out.groupby(window_col)[bank_col].transform("size")
        sizes = out.groupby(window_col)[bank_col].transform("size")
        for pos, (s, n) in enumerate(zip(share.to_numpy(), sizes.to_numpy())):
            if n >= 5 and s >= concentration_share:
                flags[pos].append("bank_concentration")
    hours = out[time_col].dt.hour.to_numpy()
    for pos, h in enumerate(hours):
        if not (7 <= h < 21):
            flags[pos].append("off_hours")
    out["flags"] = [",".join(f) for f in flags]
    out["risk"] = [len(f) for f in flags]
    return out


# ============================================================================ time
def clock_offset_seconds(frame: pd.DataFrame, a_col: str, b_col: str) -> Dict[str, float]:
    diff = (frame[a_col] - frame[b_col]).dt.total_seconds().dropna().to_numpy(dtype=float)
    if diff.size == 0:
        return {"count": 0}
    return {"count": int(diff.size), "median": float(np.median(diff)), "min": float(diff.min()), "max": float(diff.max())}


def recurring_minutes(frame: pd.DataFrame, time_col: str, filters=None) -> pd.DataFrame:
    """How often each HH:MM occurs on distinct days (finds scheduled jobs)."""
    data = apply_filters(frame, filters)
    hm = data[time_col].dt.strftime("%H:%M")
    days = data[time_col].dt.date
    table = pd.DataFrame({"hhmm": hm, "day": days}).drop_duplicates()
    counts = table["hhmm"].value_counts()
    out = pd.DataFrame({"hhmm": counts.index, "days": counts.values.astype(int)})
    return out.sort_values(["days", "hhmm"], ascending=[False, True], kind="mergesort").reset_index(drop=True)


def events_per_window(frame: pd.DataFrame, time_col: str, freq: str = "5min", by: Optional[str] = None) -> pd.DataFrame:
    keyed = frame.set_index(time_col)
    if by:
        out = keyed.groupby([pd.Grouper(freq=freq), by]).size().unstack(fill_value=0)
    else:
        out = keyed.resample(freq).size().to_frame("count")
    return out


def build_timeline(sources: Sequence[Mapping[str, Any]], start: Optional[str] = None, end: Optional[str] = None,
                   limit: int = 400) -> pd.DataFrame:
    """
    Merge events from several datasets into one chronological timeline.
    Each source: {"frame", "time_column", "lane", "label_columns": [...], "filters": [...], "id_column"}.
    """
    parts = []
    for src in sources:
        frame = apply_filters(src["frame"], src.get("filters"))
        tc = src["time_column"]
        if start:
            frame = frame[frame[tc] >= pd.Timestamp(start)]
        if end:
            frame = frame[frame[tc] <= pd.Timestamp(end)]
        if frame.empty:
            continue
        labels = frame[list(src["label_columns"])].astype(str).agg(" · ".join, axis=1)
        parts.append(pd.DataFrame({
            "time": frame[tc].to_numpy(), "lane": src["lane"], "event": labels.to_numpy(),
            "record_id": frame[src["id_column"]].astype(str).to_numpy() if src.get("id_column") else "",
            "severity": frame[src["severity_column"]].astype(str).to_numpy() if src.get("severity_column") else "",
        }))
    if not parts:
        return pd.DataFrame(columns=["time", "lane", "event", "record_id", "severity"])
    timeline = pd.concat(parts, ignore_index=True)
    return timeline.sort_values(["time", "lane", "record_id"], kind="mergesort").head(limit).reset_index(drop=True)


def gaps(frame: pd.DataFrame, time_col: str, min_minutes: float = 30) -> pd.DataFrame:
    """Silent periods longer than `min_minutes`."""
    t = frame[time_col].sort_values(kind="mergesort").reset_index(drop=True)
    delta = t.diff().dt.total_seconds() / 60.0
    mask = delta > min_minutes
    return pd.DataFrame({"from": t.shift(1)[mask].to_numpy(), "to": t[mask].to_numpy(), "minutes": np.round(delta[mask].to_numpy(), 1)})
