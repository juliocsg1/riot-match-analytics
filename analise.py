"""Análise de partidas de League of Legends via Riot API.

Dado um conjunto de jogadores e um confronto de bot lane, responde:
qual ADC tem o melhor desempenho jogando ao lado de um suporte específico
contra uma dupla inimiga específica?

Métricas por ADC:
  - win rate
  - % de partidas com vantagem de ouro no minuto 15
  - média das duas

Uso:
  python analise.py --jogadores jogadores.txt --sup Lulu --adc-inimigo Caitlyn --sup-inimigo Morgana
"""
import argparse
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from dotenv import load_dotenv

from riot_api import RiotClient, RiotApiError

load_dotenv()


def ler_jogadores(caminho):
    """Lê o arquivo de jogadores no formato 'Nome#TAG', um por linha.

    Linhas vazias e comentários (#) no começo da linha são ignorados.
    """
    jogadores = []
    with open(caminho, encoding="utf-8") as f:
        for linha in f:
            linha = linha.strip()
            if not linha or linha.startswith("#"):
                continue
            if "#" not in linha:
                print(f"Ignorando '{linha}': formato esperado é Nome#TAG")
                continue
            nome, tag = linha.rsplit("#", 1)
            jogadores.append((nome.strip(), tag.strip()))
    return jogadores


def identificar_botlane(participantes, time_jogador):
    """Separa ADC e suporte dos dois times."""
    lane = {"adc_aliado": None, "sup_aliado": None,
            "adc_inimigo": None, "sup_inimigo": None}

    for p in participantes:
        aliado = p["teamId"] == time_jogador
        if p["teamPosition"] == "BOTTOM":
            lane["adc_aliado" if aliado else "adc_inimigo"] = p
        elif p["teamPosition"] == "UTILITY":
            lane["sup_aliado" if aliado else "sup_inimigo"] = p

    return lane


# Quanto o frame encontrado pode se afastar do minuto pedido antes de ser
# descartado. Os frames da timeline vêm de minuto em minuto, então 60s de
# folga aceita o frame vizinho e recusa partidas que acabaram antes.
TOLERANCIA_MS = 60 * 1000


def frame_mais_proximo(frames, minuto):
    """Frame mais próximo do minuto pedido, ou None se a partida acabou antes.

    Sem o limite de tolerância, uma partida encerrada aos 8 minutos devolveria
    o frame dos 8 como se fosse o dos 15, misturando dado de início de jogo
    na estatística.
    """
    alvo_ms = minuto * 60 * 1000
    frame = min(frames, key=lambda f: abs(f["timestamp"] - alvo_ms), default=None)

    if frame is None or abs(frame["timestamp"] - alvo_ms) > TOLERANCIA_MS:
        return None

    return frame


def vantagem_de_ouro(timeline, id_adc_aliado, id_adc_inimigo, minuto=15):
    """Diferença de ouro entre os dois ADCs no minuto informado.

    Os participantFrames da timeline são indexados por participantId
    (string de "1" a "10"), não por puuid.
    """
    frames = timeline.get("info", {}).get("frames", [])
    if not frames:
        return None

    frame = frame_mais_proximo(frames, minuto)
    if not frame:
        return None

    pf = frame.get("participantFrames", {})
    aliado = pf.get(str(id_adc_aliado))
    inimigo = pf.get(str(id_adc_inimigo))
    if not aliado or not inimigo:
        return None

    return aliado["totalGold"] - inimigo["totalGold"]


def analisar_partida(cliente, match_id, puuid, sup, adc_inimigo, sup_inimigo, minuto):
    """Retorna (chave, adc_aliado, ganhou, vantagem_ouro) se a partida bate com
    o confronto procurado; None caso contrário.

    `chave` é o par (match_id, teamId) e serve para não contar a mesma bot lane
    duas vezes quando dois jogadores da lista jogaram a mesma partida.
    """
    match = cliente.get_match(match_id)
    if not match or "info" not in match:
        return None

    participantes = match["info"]["participants"]

    jogador = next((p for p in participantes if p["puuid"] == puuid), None)
    if not jogador:
        return None

    lane = identificar_botlane(participantes, jogador["teamId"])
    if not all(lane.values()):
        return None

    # O confronto precisa bater exatamente
    if lane["sup_aliado"]["championName"] != sup:
        return None
    if lane["adc_inimigo"]["championName"] != adc_inimigo:
        return None
    if lane["sup_inimigo"]["championName"] != sup_inimigo:
        return None

    # Só busca a timeline (1 request a mais) quando a partida interessa
    timeline = cliente.get_timeline(match_id)
    ouro = None
    if timeline:
        ouro = vantagem_de_ouro(
            timeline,
            lane["adc_aliado"]["participantId"],
            lane["adc_inimigo"]["participantId"],
            minuto,
        )

    chave = (match_id, jogador["teamId"])
    return chave, lane["adc_aliado"]["championName"], jogador["win"], ouro


def analisar_jogador(cliente, nome, tag, sup, adc_inimigo, sup_inimigo,
                     minuto, workers, ja_contadas):
    resultados = defaultdict(lambda: {"vitorias": 0, "jogos": 0, "ouro_positivo": 0, "sem_timeline": 0})

    try:
        puuid = cliente.get_puuid(nome, tag)
    except RiotApiError as e:
        print(f"  {e}")
        return resultados

    if not puuid:
        print(f"  Jogador '{nome}#{tag}' não encontrado.")
        return resultados

    match_ids = cliente.get_match_ids(puuid)
    if not match_ids:
        print("  Nenhuma partida ranqueada encontrada.")
        return resultados

    print(f"  {len(match_ids)} partidas para analisar...")

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(analisar_partida, cliente, mid, puuid,
                            sup, adc_inimigo, sup_inimigo, minuto)
            for mid in match_ids
        ]
        for future in as_completed(futures):
            try:
                resultado = future.result()
            except RiotApiError as e:
                print(f"  {e}")
                continue

            if not resultado:
                continue

            chave, adc, ganhou, ouro = resultado

            # A mesma bot lane pode aparecer para mais de um jogador da lista
            if chave in ja_contadas:
                continue
            ja_contadas.add(chave)

            resultados[adc]["jogos"] += 1
            if ganhou:
                resultados[adc]["vitorias"] += 1
            if ouro is None:
                resultados[adc]["sem_timeline"] += 1
            elif ouro > 0:
                resultados[adc]["ouro_positivo"] += 1

    return resultados


def somar(lista_resultados):
    total = defaultdict(lambda: {"vitorias": 0, "jogos": 0, "ouro_positivo": 0, "sem_timeline": 0})
    for resultado in lista_resultados:
        for adc, stats in resultado.items():
            for chave, valor in stats.items():
                total[adc][chave] += valor
    return total


def imprimir_relatorio(resultados, minuto, minimo_jogos):
    if not resultados:
        print("\nNenhuma partida bateu com o confronto procurado.")
        return

    print(f"\n{'ADC':<16} {'Jogos':>6} {'Win rate':>10} {f'Ouro+ {minuto}min':>14} {'Média':>8}")
    print("-" * 58)

    linhas = []
    for adc, stats in resultados.items():
        if stats["jogos"] < minimo_jogos:
            continue
        # Partidas sem timeline não entram no denominador do ouro
        com_ouro = stats["jogos"] - stats["sem_timeline"]
        winrate = stats["vitorias"] / stats["jogos"] * 100
        perc_ouro = stats["ouro_positivo"] / com_ouro * 100 if com_ouro else 0
        linhas.append((adc, stats["jogos"], winrate, perc_ouro, (winrate + perc_ouro) / 2))

    for adc, jogos, winrate, perc_ouro, media in sorted(linhas, key=lambda x: -x[4]):
        print(f"{adc:<16} {jogos:>6} {winrate:>9.1f}% {perc_ouro:>13.1f}% {media:>7.1f}%")

    descartados = sum(1 for s in resultados.values() if s["jogos"] < minimo_jogos)
    if descartados:
        print(f"\n{descartados} ADC(s) omitido(s) por ter menos de {minimo_jogos} jogos.")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--jogadores", default="jogadores.txt",
                        help="Arquivo com os Riot IDs, um por linha (padrão: jogadores.txt)")
    parser.add_argument("--sup", required=True, help="Suporte aliado (ex: Lulu)")
    parser.add_argument("--adc-inimigo", required=True, help="ADC inimigo (ex: Caitlyn)")
    parser.add_argument("--sup-inimigo", required=True, help="Suporte inimigo (ex: Morgana)")
    parser.add_argument("--minuto", type=int, default=15,
                        help="Minuto usado na comparação de ouro (padrão: 15)")
    parser.add_argument("--min-jogos", type=int, default=3,
                        help="Mínimo de jogos para o ADC aparecer no relatório (padrão: 3)")
    parser.add_argument("--regiao", default="americas",
                        choices=["americas", "europe", "asia", "sea"],
                        help="Roteamento regional (padrão: americas)")
    parser.add_argument("--workers", type=int, default=5,
                        help="Requisições em paralelo (padrão: 5)")
    args = parser.parse_args()

    try:
        cliente = RiotClient(regiao=args.regiao)
    except RiotApiError as e:
        print(e)
        return 1

    jogadores = ler_jogadores(args.jogadores)
    if not jogadores:
        print(f"Nenhum jogador válido em '{args.jogadores}'.")
        return 1

    print(f"Confronto: {args.sup} + ADC  vs  {args.adc_inimigo} + {args.sup_inimigo}")
    print(f"{len(jogadores)} jogador(es) na lista.\n")

    inicio = time.time()
    todos = []
    ja_contadas = set()  # (match_id, teamId) já somados, para não duplicar
    for nome, tag in jogadores:
        print(f"Analisando {nome}#{tag}...")
        todos.append(analisar_jogador(cliente, nome, tag, args.sup,
                                      args.adc_inimigo, args.sup_inimigo,
                                      args.minuto, args.workers, ja_contadas))

    imprimir_relatorio(somar(todos), args.minuto, args.min_jogos)
    print(f"\nTempo total: {time.time() - inicio:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
