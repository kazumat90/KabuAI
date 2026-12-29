import pandas as pd
import exchange_calendars as xcals

from functools import lru_cache


class MarketCalendarError(Exception):
    pass


@lru_cache(maxsize=1)
def get_calendar():

    return xcals.get_calendar("XTKS")


def japan_time(value=None):

    if value is None:

        return pd.Timestamp.now(
            tz="Asia/Tokyo"
        )

    timestamp = pd.Timestamp(value)

    if timestamp.tzinfo is None:

        raise MarketCalendarError(
            "Timezone required"
        )

    return timestamp.tz_convert(
        "Asia/Tokyo"
    )


def is_trading_day(value=None):

    current = japan_time(value)

    session = pd.Timestamp(
        current.date()
    )

    return bool(
        get_calendar().is_session(session)
    )


def previous_trading_day(value=None):

    current = japan_time(value)

    calendar = get_calendar()

    session = calendar.date_to_session(
        pd.Timestamp(current.date()),
        direction="previous"
    )

    if session.date() == current.date():

        session = calendar.previous_session(
            session
        )

    return session.date()


def next_trading_day(value=None):

    current = japan_time(value)

    calendar = get_calendar()

    session = calendar.date_to_session(
        pd.Timestamp(current.date()),
        direction="next"
    )

    if session.date() == current.date():

        session = calendar.next_session(
            session
        )

    return session.date()


def is_morning_window(value=None):

    current = japan_time(value)

    if not is_trading_day(current):
        return False

    minutes = (
        current.hour * 60
        + current.minute
    )

    return 560 <= minutes < 660


def get_market_status(value=None):

    current = japan_time(value)

    trading_day = is_trading_day(current)

    return {
        "current_time": current.isoformat(),
        "trading_day": trading_day,
        "morning_window": is_morning_window(current),
        "previous_trading_day": str(
            previous_trading_day(current)
        ),
        "next_trading_day": str(
            next_trading_day(current)
        )
    }


if __name__ == "__main__":

    import json

    print(json.dumps(
        get_market_status(),
        indent=2,
        ensure_ascii=False
    ))
