import threading
from urllib.parse import urlsplit

import requests

from config import Config


class KabuAPIError(Exception):
    pass


class KabuAPI:

    def __init__(self):
        self.base_url = Config.KABU_API_BASE_URL
        self.timeout = Config.KABU_API_TIMEOUT
        self._token = None
        self._lock = threading.Lock()

    @property
    def authenticated(self):
        return self._token is not None

    def _check_config(self):

        if not Config.KABU_API_ENABLED:
            raise KabuAPIError("API通信が無効です")

        if not Config.KABU_API_PASSWORD:
            raise KabuAPIError("APIパスワードが未設定です")

        allowed_urls = {
            "http://localhost:18080/kabusapi",
            "http://localhost:18081/kabusapi"
        }

        if self.base_url not in allowed_urls:
            raise KabuAPIError("許可されていない接続先です")

        if not 1 <= self.timeout <= 60:
            raise KabuAPIError("タイムアウト設定が不正です")

    def authenticate(self):

        with self._lock:

            self._check_config()

            if self._token is not None:
                return True

            try:
                with requests.Session() as session:

                    session.trust_env = False

                    response = session.post(
                        f"{self.base_url}/token",
                        json={
                            "APIPassword": Config.KABU_API_PASSWORD
                        },
                        timeout=self.timeout,
                        allow_redirects=False
                    )

            except requests.exceptions.Timeout:
                raise KabuAPIError(
                    "API接続がタイムアウトしました"
                ) from None

            except requests.exceptions.ConnectionError:
                raise KabuAPIError(
                    "kabuステーションに接続できません"
                ) from None

            except requests.exceptions.RequestException:
                raise KabuAPIError(
                    "API通信エラー"
                ) from None

            if response.status_code != 200:
                raise KabuAPIError(
                    f"認証失敗: HTTP {response.status_code}"
                )

            try:
                data = response.json()
            except ValueError:
                raise KabuAPIError(
                    "API応答がJSON形式ではありません"
                ) from None

            if not isinstance(data, dict):
                raise KabuAPIError("API応答形式が不正です")

            token = data.get("Token")

            if data.get("ResultCode") != 0:
                raise KabuAPIError("API認証に失敗しました")

            if not isinstance(token, str) or not token:
                raise KabuAPIError(
                    "認証トークンを取得できませんでした"
                )

            self._token = token

            return True



    def get_ranking(self, ranking_type=1, exchange="T"):

        if ranking_type not in range(1, 8):
            raise KabuAPIError("ランキング種別が不正です")

        if exchange not in {
            "ALL", "T", "TP", "TS", "TG", "M", "FK", "S"
        }:
            raise KabuAPIError("市場指定が不正です")

        with self._lock:

            self._check_config()

            if not self._token:
                raise KabuAPIError(
                    "先にAPI認証を行ってください"
                )

            try:
                with requests.Session() as session:

                    session.trust_env = False

                    response = session.get(
                        f"{self.base_url}/ranking",
                        headers={
                            "X-API-KEY": self._token
                        },
                        params={
                            "Type": ranking_type,
                            "ExchangeDivision": exchange
                        },
                        timeout=self.timeout,
                        allow_redirects=False
                    )

            except requests.exceptions.Timeout:
                raise KabuAPIError(
                    "ランキング取得がタイムアウトしました"
                ) from None

            except requests.exceptions.RequestException:
                raise KabuAPIError(
                    "ランキング取得時の通信エラー"
                ) from None

            if response.status_code == 401:
                self._token = None
                raise KabuAPIError(
                    "認証が無効です。再認証してください"
                )

            if response.status_code != 200:
                raise KabuAPIError(
                    f"ランキング取得失敗: HTTP {response.status_code}"
                )

            try:
                data = response.json()
            except ValueError:
                raise KabuAPIError(
                    "API応答がJSON形式ではありません"
                ) from None

            if not isinstance(data, dict):
                raise KabuAPIError("API応答形式が不正です")

            ranking = data.get("Ranking")

            if ranking is None and "Ranking" in data:
                ranking = []

            if not isinstance(ranking, list):
                raise KabuAPIError("ランキング形式が不正です")

            if not all(isinstance(row, dict) for row in ranking):
                raise KabuAPIError("ランキング項目が不正です")

            return {
                "Type": ranking_type,
                "ExchangeDivision": exchange,
                "Ranking": ranking
            }


kabu_api = KabuAPI()


