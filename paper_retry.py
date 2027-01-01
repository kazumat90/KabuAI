from kabu_api import KabuAPIError
from paper_recovery_config import PaperRecoveryConfig as C


class MonitorRetry:

    def __init__(self):

        self.failures = 0

    def reset(self):

        self.failures = 0

    def next_delay(self):

        self.failures += 1

        exponent = min(self.failures - 1, 10)

        return min(
            C.INITIAL_RETRY_SECONDS * (2 ** exponent),
            C.MAX_RETRY_SECONDS
        )

    def execute(self, operation):

        try:

            result = operation()

        except KabuAPIError:

            return {
                "status": "API_RETRY",
                "consecutive_failures": self.failures + 1,
                "retry_after_seconds": self.next_delay(),
                "order_allowed": False
            }

        recovered = self.failures

        self.reset()

        if recovered:

            result["recovered"] = True
            result["previous_failures"] = recovered

        return result
