# Riot Match Analytics

Análise de partidas ranqueadas de League of Legends usando a **Riot Games API**.

Responde a uma pergunta específica de bot lane: *dado um suporte aliado e uma dupla inimiga,
qual ADC teve o melhor desempenho nesse confronto?* O resultado é um ranking por win rate e
por vantagem de ouro no minuto 15.

## O que ele faz

```
Riot IDs  →  PUUID (Account-V1)  →  IDs de partida (Match-V5)  →  partida + timeline
                                                                        ↓
                                                    filtro do confronto exato
                                                                        ↓
                                              agregação por ADC → relatório
```

1. Converte cada Riot ID (`Nome#TAG`) em PUUID
2. Busca até 100 partidas ranqueadas Solo/Duo por jogador
3. Mantém apenas as partidas em que a bot lane bate exatamente com o confronto procurado
4. Nessas partidas, busca a timeline e compara o ouro dos dois ADCs no minuto escolhido
5. Agrega tudo e imprime win rate, % de partidas com vantagem de ouro, e a média

## Exemplo

```
$ python analise.py --jogadores jogadores.txt --sup Lulu --adc-inimigo Caitlyn --sup-inimigo Morgana

Confronto: Lulu + ADC  vs  Caitlyn + Morgana
12 jogador(es) na lista.

Analisando Fulano#BR1...
  100 partidas para analisar...
...

ADC               Jogos   Win rate   Ouro+ 15min    Média
----------------------------------------------------------
Kai'Sa               14      64.3%         71.4%    67.9%
Jinx                  9      55.6%         55.6%    55.6%
Ezreal                6      50.0%         33.3%    41.7%

2 ADC(s) omitido(s) por ter menos de 3 jogos.
```

## Tecnologias

- **Python 3.13**
- **Riot Games API** — Account-V1 e Match-V5 (partida + timeline)
- **requests** — cliente HTTP com tratamento de rate limit
- **ThreadPoolExecutor** — busca de partidas em paralelo
- **python-dotenv** — chave de API fora do código

## Como rodar

Você precisa de uma chave em [developer.riotgames.com](https://developer.riotgames.com).
Chaves de desenvolvimento **expiram a cada 24 horas**.

```bash
git clone https://github.com/juliocsg1/riot-match-analytics.git
cd riot-match-analytics

python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux / macOS

pip install -r requirements.txt
```

Configure a chave:

```bash
cp .env.example .env
# edite .env e coloque sua RIOT_API_KEY
```

Confira se a chave está válida antes de rodar a análise inteira:

```bash
python verificar_chave.py Fulano#BR1
```

Monte a lista de jogadores e rode:

```bash
cp jogadores.exemplo.txt jogadores.txt
# edite jogadores.txt — um Riot ID por linha, formato Nome#TAG

python analise.py --sup Lulu --adc-inimigo Caitlyn --sup-inimigo Morgana
```

### Opções

| Argumento | Padrão | Descrição |
|---|---|---|
| `--jogadores` | `jogadores.txt` | Arquivo com os Riot IDs |
| `--sup` | obrigatório | Suporte aliado |
| `--adc-inimigo` | obrigatório | ADC inimigo |
| `--sup-inimigo` | obrigatório | Suporte inimigo |
| `--minuto` | `15` | Minuto da comparação de ouro |
| `--min-jogos` | `3` | Mínimo de jogos para o ADC aparecer |
| `--regiao` | `americas` | `americas`, `europe`, `asia` ou `sea` |
| `--workers` | `5` | Requisições em paralelo |

## Estrutura

```
├── analise.py            CLI, filtro do confronto e agregação das métricas
├── riot_api.py           Cliente da Riot API — rate limit, backoff e erros
├── verificar_chave.py    Testa rapidamente se a chave está válida
└── jogadores.exemplo.txt Modelo do arquivo de entrada
```

## Detalhes de implementação

**Rate limit.** A Riot devolve `429` com header `Retry-After`; o cliente respeita esse valor
em vez de chutar um `sleep`. Erros `5xx` usam backoff exponencial. `401` e `403` param na
hora com mensagem explicando que a chave provavelmente expirou.

**Economia de requisições.** A timeline só é buscada depois que a partida passa pelo filtro
do confronto — de 100 partidas, normalmente menos de 15 interessam. Isso corta quase toda a
segunda rodada de chamadas.

**Vantagem de ouro.** Os `participantFrames` da timeline são indexados por `participantId`
(`"1"` a `"10"`), não por PUUID. O mapeamento é feito a partir dos participantes da partida.
Partidas sem timeline disponível ficam fora do denominador do percentual de ouro, em vez de
contarem como "sem vantagem".

**Partidas curtas são descartadas.** Se o jogo acabou antes do minuto pedido — rendição
cedo, remake — o frame mais próximo seria o do minuto 8 ou 12. Usá-lo como se fosse o do
minuto 15 misturaria dado de início de jogo na estatística, então há uma tolerância de
60 segundos: fora disso, a partida entra no total mas não no cálculo de ouro.

**Sem contagem dupla.** Dois jogadores da sua lista podem ter jogado a mesma partida. O
par `(match_id, teamId)` é registrado a cada contagem, então a mesma bot lane não entra
duas vezes no resultado.

## Privacidade

`jogadores.txt` contém Riot IDs de pessoas reais e está no `.gitignore`. O repositório traz
apenas `jogadores.exemplo.txt` com contas públicas de jogadores profissionais.

## Limitações conhecidas

- Chaves de desenvolvimento expiram em 24h — para uso contínuo é preciso uma chave de
  produção aprovada pela Riot.
- Match-V5 devolve no máximo 100 partidas por requisição.
- Confrontos muito específicos podem render poucas partidas; use `--min-jogos` para não
  tirar conclusão de amostra pequena.
