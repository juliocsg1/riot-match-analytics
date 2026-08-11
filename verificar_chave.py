"""Verifica se a RIOT_API_KEY do .env está válida.

Chaves de desenvolvimento da Riot expiram em 24h — este script diz
rapidamente se o problema é a chave antes de rodar a análise inteira.

Uso:
  python verificar_chave.py Fulano#BR1
"""
import sys

from dotenv import load_dotenv

from riot_api import RiotClient, RiotApiError

load_dotenv()


def main():
    if len(sys.argv) < 2 or "#" not in sys.argv[1]:
        print("Uso: python verificar_chave.py Nome#TAG")
        return 1

    nome, tag = sys.argv[1].rsplit("#", 1)

    try:
        cliente = RiotClient()
    except RiotApiError as e:
        print(f"[erro] {e}")
        return 1

    try:
        puuid = cliente.get_puuid(nome, tag)
    except RiotApiError as e:
        print(f"[erro] {e}")
        return 1

    if not puuid:
        print(f"[aviso] Chave válida, mas o Riot ID '{nome}#{tag}' não foi encontrado.")
        return 1

    print(f"[ok] Chave válida. PUUID encontrado: {puuid[:16]}...")

    partidas = cliente.get_match_ids(puuid, count=1)
    if partidas:
        print(f"[ok] Match-V5 respondendo. Última partida: {partidas[0]}")
    else:
        print("[aviso] Nenhuma partida ranqueada Solo/Duo encontrada para esse jogador.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
