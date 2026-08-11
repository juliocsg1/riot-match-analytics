"""Cliente da Riot Games API — Account-V1 e Match-V5.

Trata rate limit (429) com respeito ao header Retry-After e faz retry
com backoff nos erros de servidor.
"""
import os
import time

import requests

BASE_ACCOUNT = "https://{regiao}.api.riotgames.com/riot/account/v1"
BASE_MATCH = "https://{regiao}.api.riotgames.com/lol/match/v5"

# Fila ranqueada Solo/Duo. Ver: https://static.developer.riotgames.com/docs/lol/queues.json
QUEUE_SOLO_DUO = 420


class RiotApiError(Exception):
    pass


class RiotClient:
    def __init__(self, api_key=None, regiao="americas", timeout=10):
        self.api_key = api_key or os.getenv("RIOT_API_KEY")
        if not self.api_key:
            raise RiotApiError(
                "RIOT_API_KEY não encontrada. Copie .env.example para .env e "
                "coloque sua chave de https://developer.riotgames.com"
            )
        self.regiao = regiao
        self.timeout = timeout
        self.headers = {"X-Riot-Token": self.api_key}

    def _get(self, url, max_retries=3):
        """GET com tratamento de rate limit e erros temporários."""
        for tentativa in range(max_retries):
            res = requests.get(url, headers=self.headers, timeout=self.timeout)

            if res.status_code == 200:
                return res.json()

            if res.status_code == 429:
                espera = int(res.headers.get("Retry-After", 1))
                print(f"  Rate limit atingido, aguardando {espera}s...")
                time.sleep(espera)
                continue

            if res.status_code in (500, 502, 503, 504):
                espera = 2 ** tentativa
                print(f"  Erro {res.status_code} no servidor da Riot, tentando de novo em {espera}s...")
                time.sleep(espera)
                continue

            if res.status_code == 401:
                raise RiotApiError("Chave de API inválida (401).")
            if res.status_code == 403:
                raise RiotApiError(
                    "Chave de API expirada ou sem permissão (403). "
                    "Chaves de desenvolvimento expiram em 24h."
                )
            if res.status_code == 404:
                return None

            raise RiotApiError(f"Erro {res.status_code} em {url}: {res.text}")

        return None

    def get_puuid(self, game_name, tag_line):
        """Busca o PUUID a partir do Riot ID (ex: 'Fulano' + 'BR1').

        O endpoint antigo /summoners/by-name foi descontinuado pela Riot;
        hoje a identificação é feita por Riot ID via Account-V1.
        """
        base = BASE_ACCOUNT.format(regiao=self.regiao)
        conta = self._get(f"{base}/accounts/by-riot-id/{game_name}/{tag_line}")
        if not conta:
            return None
        return conta["puuid"]

    def get_match_ids(self, puuid, count=100, queue=QUEUE_SOLO_DUO):
        base = BASE_MATCH.format(regiao=self.regiao)
        url = f"{base}/matches/by-puuid/{puuid}/ids?count={count}&queue={queue}"
        return self._get(url) or []

    def get_match(self, match_id):
        base = BASE_MATCH.format(regiao=self.regiao)
        return self._get(f"{base}/matches/{match_id}")

    def get_timeline(self, match_id):
        """Timeline da partida — é daqui que saem os frames minuto a minuto.

        Endpoint separado do /matches/{id}. Sem ele não há dado de ouro por tempo.
        """
        base = BASE_MATCH.format(regiao=self.regiao)
        return self._get(f"{base}/matches/{match_id}/timeline")
