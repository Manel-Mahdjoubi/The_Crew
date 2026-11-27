"""
Algerian public-holiday calendar used by the activity forecast (extension E1).

Source (public, non-personal reference data, allowed by specification §4 rule 3):
the fixed-date legal holidays of Algeria, set by Law No. 63-278 of
26 July 1963 as amended (Yennayer, 12 January, has been a paid public holiday
since 2018). Public reference for checking:
https://www.timeanddate.com/holidays/algeria/

Only fixed-date holidays are listed. The Islamic (lunar) holidays depend on
moon sighting, and none of them falls inside the period this calendar is
declared complete for (CALENDAR_COMPLETE_FROM to CALENDAR_COMPLETE_UNTIL).
The last one before it is Mawlid an-Nabawi 1448, around 25 August 2026, and
the next is Eid al-Fitr 1448, around March 2027. Before using the forecast
outside that period, add the lunar dates from an official announcement.
"""

from datetime import date

import pandas as pd

FIXED_HOLIDAYS = {
    (1, 1): "New Year's Day",
    (1, 12): "Yennayer (Amazigh New Year)",
    (5, 1): "Labour Day",
    (7, 5): "Independence Day",
    (11, 1): "Revolution Day",
}

CALENDAR_COMPLETE_FROM = date(2026, 9, 1)
CALENDAR_COMPLETE_UNTIL = date(2026, 12, 31)


def holiday_name(day):
    """Name of the public holiday on `day`, or None."""
    day = pd.Timestamp(day)
    return FIXED_HOLIDAYS.get((day.month, day.day))


def is_public_holiday(day):
    return holiday_name(day) is not None


def calendar_is_complete(day):
    """True if every public holiday on `day` is known to this calendar."""
    day = pd.Timestamp(day).date()
    return CALENDAR_COMPLETE_FROM <= day <= CALENDAR_COMPLETE_UNTIL
