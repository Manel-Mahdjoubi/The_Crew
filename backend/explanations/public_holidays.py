"""
Algerian public holidays, used to give context to an explanation (for example,
"this day is a public holiday").

Source: the fixed-date legal holidays of Algeria (Law No. 63-278 of
26 July 1963 as amended; Yennayer since 2018). Public reference:
https://www.timeanddate.com/holidays/algeria/
Islamic (lunar) holidays are not listed. None falls between 1 Sep and
31 Dec 2026, which covers the data.

The same list exists in backend/forecast/holidays.py, which is not merged
yet. Once both are on main, keep one shared copy.
"""

import pandas as pd

FIXED_HOLIDAYS = {
    (1, 1): "New Year's Day",
    (1, 12): "Yennayer (Amazigh New Year)",
    (5, 1): "Labour Day",
    (7, 5): "Independence Day",
    (11, 1): "Revolution Day",
}


def holiday_name(day):
    day = pd.Timestamp(day)
    return FIXED_HOLIDAYS.get((day.month, day.day))
