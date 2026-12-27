"""Google Analytics cookie custom event formatter helpers."""

from plaso.formatters import interface
from plaso.formatters import manager


class GoogleAnalyticsUtmzFormatterHelper(interface.CustomEventFormatterHelper):
    """Google Analytics __utmz cookie formatter helper."""

    IDENTIFIER = "google_analytics_utmz"

    def FormatEventValues(self, output_mediator, event_values):
        """Formats event values using the helper.

        Args:
          output_mediator (OutputMediator): output mediator.
          event_values (dict[str, object]): event values.
        """
        cookie_values = event_values.get("cookie_values")
        if not isinstance(cookie_values, (list, tuple)):
            return

        for item in cookie_values:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                key, value = item
                if isinstance(key, str) and value not in (None, ""):
                    event_values.setdefault(key, value)


manager.FormattersManager.RegisterEventFormatterHelper(
    GoogleAnalyticsUtmzFormatterHelper
)
