"""Reading dates people type: spreadsheets (any order, any language of the two we know) and short requests like
"vacation 5-7 jan, morning". Nothing here guesses silently: an order that can't be told comes back as "unsure"."""
import datetime as dt
import re
import unicodedata

MONTHS = {}
for _i, _names in enumerate(["jan january janv janvier", "feb february fev fevr fevrier", "mar march mars", "apr april avr avril", "may mai",
                             "jun june juin", "jul july juil juillet", "aug august aout", "sep sept september septembre",
                             "oct october octobre", "nov november novembre", "dec december decembre"], 1):
    for _n in _names.split():
        MONTHS[_n] = _i
DAYS = {n: i for i, ns in enumerate(["monday mon lundi", "tuesday tue mardi", "wednesday wed mercredi", "thursday thu jeudi",
                                     "friday fri vendredi", "saturday sat samedi", "sunday sun dimanche"]) for n in ns.split()}


def plain(s):
    """Lower case, no accents, single spaces."""
    s = unicodedata.normalize("NFKD", str(s or ""))
    return re.sub(r"\s+", " ", "".join(ch for ch in s if not unicodedata.combining(ch))).strip().lower()


def _make(y, m, d):
    y = int(y)
    try:
        return dt.date(y + 2000 if y < 100 else y, int(m), int(d))
    except ValueError:
        return None


_NUM = re.compile(r"^(\d{1,2})([./\- ])(\d{1,2})\2(\d{2}|\d{4})\b")


def order_of(values):
    """How a whole column writes its dates: "dmy", "mdy", "fine" (nothing to tell apart), "unsure" or "mixed"."""
    first = second = False
    loose = 0
    for v in values:
        m = _NUM.match(plain(v))
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(3))
        if a > 12 >= b:
            first = True
        elif b > 12 >= a:
            second = True
        elif a != b:
            loose += 1
    if first and second:
        return "mixed"
    if first or second:
        return "dmy" if first else "mdy"
    return "unsure" if loose else "fine"


def parse(v, order="dmy"):
    """One date from a spreadsheet cell, or None."""
    s = plain(v)
    if not s:
        return None
    if re.match(r"^\d{5}(\.\d+)?$", s):   # Excel's own day number
        n = int(float(s))
        return dt.date(1899, 12, 30) + dt.timedelta(days=n) if 30000 <= n <= 60000 else None
    m = re.match(r"^(\d{4})[./\-](\d{1,2})[./\-](\d{1,2})\b", s)
    if m:
        return _make(*m.groups())
    m = _NUM.match(s)
    if m:
        a, b, y = m.group(1), m.group(3), m.group(4)
        return _make(y, b, a) if order != "mdy" else _make(y, a, b)
    s = re.sub(r"^(%s)\.?,? " % "|".join(sorted(DAYS, key=len, reverse=True)), "", s)
    m = re.match(r"^(\d{1,2})(?:st|nd|rd|th|er)?[ .\-]+([a-z]+)\.?,?[ \-]+(\d{4}|\d{2})\b", s)
    if m and m.group(2) in MONTHS:
        return _make(m.group(3), MONTHS[m.group(2)], m.group(1))
    m = re.match(r"^([a-z]+)\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})\b", s)
    if m and m.group(1) in MONTHS:
        return _make(m.group(3), MONTHS[m.group(1)], m.group(2))
    return None


def number(v):
    """'1,5' '1.5' '½' '1½' '10 days' -> float, or None."""
    s = plain(str(v or "").replace("\u00bd", ".5")).replace(" ", "")
    m = re.match(r"^(-?\d*[.,]?\d+)(d|days?|j|jours?)?$", s)
    return float(m.group(1).replace(",", ".")) if m else None


def _coming(m, d, year, today):
    if year:
        return _make(year, m, d)
    x = _make(today.year, m, d)
    if x is not None and x < today - dt.timedelta(days=30):   # "5 jan" in December is next January
        x = _make(today.year + 1, m, d)
    return x


def spoken(text, today):
    """(first day, last day, part) in a short request; days are None when none were found.
    Knows 2027-01-05, 5-7 jan, jan 5 to 8, 28 dec to 3 jan, today, tomorrow, monday."""
    s = plain(text)
    part = ""
    if re.search(r"\b(morning|matin|am)\b", s):
        part = "am"
    elif re.search(r"\b(afternoon|apres-midi|pm)\b", s):
        part = "pm"
    found = []   # (position, date)
    iso = r"\b(\d{4})-(\d{2})-(\d{2})\b"
    for m in re.finditer(iso, s):
        found.append((m.start(), _make(*m.groups())))
    rest = re.sub(iso, lambda m: " " * len(m.group(0)), s)
    mon = "(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\b\.?"
    num = r"(\d{1,2})(?:st|nd|rd|th|er)?"
    gap = r"\s*(?:-|\u2013|to|till|until|au|a)\s*"
    year = r"(?:,?\s+(\d{4}))?"

    def blank(m):
        return " " * len(m.group(0))
    for rx, pick in ((num + gap + num + r"\s+" + mon + year, lambda g: [(g[2], g[0], g[3]), (g[2], g[1], g[3])]),
                     (r"\b" + mon + r"\s+" + num + gap + num + r"\b(?!\s*(?:" + mon + "))" + year, lambda g: [(g[0], g[1], g[-1]), (g[0], g[2], g[-1])]),
                     (num + r"\s+" + mon + year, lambda g: [(g[1], g[0], g[2])]),
                     (r"\b" + mon + r"\s+" + num + r"\b" + year, lambda g: [(g[0], g[1], g[2])])):
        for m in re.finditer(rx, rest):
            for i, (mo, d, y) in enumerate(pick(m.groups())):
                found.append((m.start() + i, _coming(MONTHS[mo], d, y, today)))
        rest = re.sub(rx, blank, rest)
    for w, n in (("day after tomorrow", 2), ("tomorrow", 1), ("demain", 1), ("today", 0), ("aujourd'hui", 0)):
        m = re.search(r"\b" + w + r"\b", rest)
        if m:
            found.append((m.start(), today + dt.timedelta(days=n)))
            rest = rest.replace(w, " " * len(w), 1)
    for m in re.finditer(r"\b(next )?(" + "|".join(sorted(DAYS, key=len, reverse=True)) + r")\b", rest):
        ahead = (DAYS[m.group(2)] - today.weekday()) % 7 or 7
        found.append((m.start(), today + dt.timedelta(days=ahead)))
    days = [d for _, d in sorted(found, key=lambda x: x[0]) if d is not None]
    if not days:
        return None, None, part
    a, b = days[0], days[1] if len(days) > 1 else days[0]
    if b < a and b.year == a.year:
        b = _make(a.year + 1, b.month, b.day) or a
    return a, b, part if a == b else ""
