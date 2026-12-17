# Next Heatpump Web

Een webapp voor de **Heative Next R290** (gelijk aan de **Adlar Aurora II**): uitlezen en, in latere versies, bedienen van de warmtepomp vanuit de browser op je telefoon of pc. Home Assistant is niet nodig.

> Geen officiële software van Heative, Adlar of HHI. Gebruik op eigen risico.

## Stand van zaken

| Fase | Inhoud | Stand |
|---|---|---|
| 1 | Gedeelde rekenkern met de HA-integratie | ✅ |
| 2 | Live overzicht, alle waarden, verbinding instellen, login | ✅ |
| 3 | Bediening en grafische stooklijn, nachtstand | ✅ |
| 4 | Geschiedenis, COP-grafieken en weekrapport | ✅ |
| 5 | Slimme regeling, fasebewaking, MQTT naar Home Assistant, weer via Open-Meteo | ✅ |
| 6 | Home Assistant-add-on en handleiding | ✅ |

<img src="docs/overzicht-telefoon.png" width="260" alt="Overzicht op een telefoon"> <img src="docs/bediening-telefoon.png" width="260" alt="Bediening met stooklijn op een telefoon"> <img src="docs/grafieken-telefoon.png" width="260" alt="Grafieken op een telefoon">

**Alles over installeren, instellen, MQTT en problemen oplossen staat in de [handleiding](docs/handleiding.md).**

## Wat je nodig hebt

- **Een RS485-naar-netwerk-gateway** op de TFT-poort van de pomp, ingesteld als Modbus-gateway (Modbus TCP ↔ RTU). Getest: Elfin **EW11A**. Ook geschikt: Ebyte **NE2-D11** (met netwerkkabel).
  - Een schakelaar tussen het TFT-display en de gateway is aan te raden, omdat er maar één partij tegelijk met de pomp kan praten.
- **Een kleine computer die altijd aan staat**, zoals een Raspberry Pi, Orange Pi (arm64), NAS of pc, met Docker.

Tuya (de wifi-module van de pomp) kan ook, maar daarmee zijn minder waarden beschikbaar.

## Installeren met Docker

```bash
mkdir warmtepomp && cd warmtepomp
curl -O https://raw.githubusercontent.com/B0bWa/Next_heatpump_web/main/docker-compose.yml
docker compose up -d
```

Open daarna `http://<ip-van-je-computer>:8099`. De eerste keer opent de pagina op **Instellingen**:

1. Vul het IP-adres van de gateway in (poort 502, Modbus-adres 1).
2. Klik op **Verbinding testen**.
3. Kies een wachtwoord en klik op **Opslaan**.

De instellingen en de geschiedenis staan in de map `data` naast `docker-compose.yml`.

### Zelf bouwen (bijvoorbeeld zolang de repo privé is)

```bash
git clone https://github.com/B0bWa/Next_heatpump_web.git
cd Next_heatpump_web
docker build -t ghcr.io/b0bwa/next_heatpump_web:latest .
docker compose up -d
```

### Als Home Assistant-add-on

Instellingen → Add-ons → Add-on Store → ⋮ → Repositories → `https://github.com/B0bWa/Next_heatpump_web`, en installeer **Warmtepomp (Next / Aurora II)**. Hij verschijnt in de zijbalk; inloggen gaat via Home Assistant.

### Proefdraaien zonder pomp

Zet `NEXTHP_SIMULATE=1` in `docker-compose.yml`. De webapp toont dan een nep-pomp.

## Bediening

Op het tabblad **Bediening**:

- **Pomp:** aan/uit (met bevestiging), modus, werkstand (Standaard/Boost/Eco), setpoints voor verwarming en tapwater, en de ingebouwde stooklijn van de pomp.
- **Stooklijn:** sleep de punten bij −10 °C en 15 °C. De webapp zet dan het aanvoersetpoint op de waarde die bij de (gemiddelde) buitentemperatuur hoort, en zet de stooklijn van de pomp zelf zolang uit. Gaat de stooklijn van de webapp uit, dan komt de oude pompstooklijn terug.
- **Nachtstand:** tussen twee tijden Eco met een lagere compressor- en ventilatorgrens. Via Tuya alleen de Eco-stand, omdat de grenzen via Tuya niet in te stellen zijn.

Bedienen kan pas als er een **wachtwoord** is ingesteld. Zonder wachtwoord is de pagina alleen om te kijken.

## Op afstand

Zet poort 8099 **niet** open in je router, want met de pagina kun je de pomp (straks) instellen. Gebruik in plaats daarvan:

- [Tailscale](https://tailscale.com), gratis, op de computer en je telefoon.
- Of een Cloudflare Tunnel.

## Instellingen via omgevingsvariabelen

| Variabele | Betekenis | Standaard |
|---|---|---|
| `NEXTHP_HOST` | IP-adres van de gateway | – |
| `NEXTHP_PORT` | Modbus-poort | 502 |
| `NEXTHP_SLAVE` | Modbus-adres van de pomp | 1 |
| `NEXTHP_SCAN_INTERVAL` | Seconden tussen uitlezingen | 30 |
| `NEXTHP_PASSWORD` | Wachtwoord van de pagina | – |
| `NEXTHP_READ_ONLY` | `1` = alleen uitlezen: nooit naar de pomp schrijven (niet via de pagina te wijzigen) | uit |
| `NEXTHP_WEB_PORT` | Poort van de webpagina | 8099 |
| `NEXTHP_SIMULATE` | `1` = nep-pomp | 0 |
| `TZ` | Tijdzone | Europe/Amsterdam |

## Hoe het in elkaar zit

De rekenkern komt rechtstreeks uit de Home Assistant-integratie [next_heatpump_homey](https://github.com/B0bWa/next_heatpump_homey): uitlezen, COP, stooklijn, PI-regeling, gebouwmodel, fasebewaking en rapport. `nexthp_web/hacompat.py` levert de paar onderdelen van Home Assistant die die code gebruikt, zodat beide projecten dezelfde code delen. Bijwerken gaat zo:

```bash
python tools/sync_core.py ../next_heatpump_homey
```

Welke versie van de integratie erin zit, staat in `nexthp_web/core/SOURCE`.

## Ontwikkelen

```bash
pip install -r requirements-dev.txt
pytest
NEXTHP_DATA=./data NEXTHP_SIMULATE=1 python -m nexthp_web
```

## Met dank aan

De registerkennis en veel ideeën komen van **HHI** ([org.hhi.adlar-heatpump](https://github.com/hhi/org.hhi.adlar-heatpump)).
