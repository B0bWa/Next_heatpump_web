# Handleiding Next Heatpump Web

Een webapp om de **Heative Next R290** (gelijk aan de **Adlar Aurora II**) uit te lezen en te bedienen, vanaf je telefoon of pc. Home Assistant is niet nodig, maar werkt er wel mee samen.

> Geen officiële software van Heative, Adlar of HHI. Gebruik op eigen risico. Verander niets aan de pomp als je niet weet wat het doet.

## 1. Wat heb je nodig

**Een verbinding met de pomp**, een van deze twee:

| | Modbus (aanbevolen) | Tuya |
|---|---|---|
| Hardware | RS485-gateway op de TFT-poort: Elfin **EW11A** of Ebyte **NE2-D11** | niets extra: de wifi-module van het display |
| Waarden | alles (±550 waarden, P/L-parameters) | de belangrijkste (±40) |
| Bediening | alles, ook nachtstand met compressorgrens | aan/uit, modus, werkstand, setpoints, pompstooklijn; nachtstand alleen Eco |
| Display | moet los (schakelaar tussen display en gateway aan te raden) | blijft werken |

**Een computer die altijd aan staat:** Raspberry Pi, Orange Pi (arm64), NAS, pc, of Home Assistant zelf (als add-on).

### Modbus-gateway instellen

- **Serieel:** 9600 baud, 8 databits, geen pariteit, 1 stopbit (8N1).
- **Werkstand:** Modbus TCP ↔ RTU (gateway), TCP-server op poort **502**.
- **Netwerk:** een vast IP-adres in je router.
- **Aansluiten:** A op A (+), B op B (−) van de RS485-aansluiting van de pomp.

**Er mag maar één programma tegelijk met de pomp praten.** Twee gateways via een RS485-hub geven door elkaar lopende antwoorden en dus verkeerde waarden. Gebruik dus de webapp óf een HA-integratie op dezelfde pomp, niet allebei. Wil je beide, laat de webapp de pomp dan via MQTT aan Home Assistant doorgeven (zie hoofdstuk 5).

### Tuya

Je hebt het IP-adres, de **Device ID**, de **Local key** en de protocolversie nodig.

1. **IP-adres, Device ID en protocol:** die vind je met een scan in je netwerk (op een computer met Docker):
   ```bash
   docker run --rm --network host python:3.12-slim sh -c "pip install -q tinytuya && python -m tinytuya scan"
   ```
2. **Local key:** haal die op met de tinytuya-wizard en een gratis Tuya-ontwikkelaarsaccount. Zie [installatie-tuya.md](https://github.com/B0bWa/next_heatpump_homey/blob/main/docs/installatie-tuya.md).

Veel Tuya-apparaten staan maar één lokale verbinding tegelijk toe.

## 2. Installeren

### Met Docker (Raspberry Pi, Orange Pi, NAS, pc)

```bash
curl -fsSL https://get.docker.com | sudo sh        # Docker, eenmalig
mkdir warmtepomp && cd warmtepomp
curl -O https://raw.githubusercontent.com/B0bWa/Next_heatpump_web/main/docker-compose.yml
docker compose up -d
```

Open `http://<ip-van-de-computer>:8099`. Bijwerken gaat zo:

```bash
docker compose pull && docker compose up -d
```

### Als Home Assistant-add-on

1. Ga in Home Assistant naar Instellingen → Add-ons → Add-on Store → ⋮ → **Repositories**.
2. Voeg `https://github.com/B0bWa/Next_heatpump_web` toe.
3. Installeer **Warmtepomp (Next / Aurora II)** en start hem.
4. Zet "Weergeven in zijbalk" aan.

Via Home Assistant ben je al ingelogd: een eigen wachtwoord is dan niet nodig.

## 3. Eerste keer instellen

1. **Verbinding:** de pagina opent op **Instellingen**. Kies Modbus of Tuya, vul het IP-adres in en klik op **Verbinding testen**.
2. **Wachtwoord:** kies er een en klik op **Opslaan**. Zonder wachtwoord kun je alleen kijken, niet bedienen.
3. **Weer (optioneel):** zet het weer aan en vul je locatie in (knop "Mijn locatie gebruiken"). Dat is nodig voor de windcorrectie en de zonnestand.
4. **Op je telefoon:** kies in de browser **Toevoegen aan beginscherm**. Dan opent de pagina als een app.

## 4. De tabbladen

### Overzicht
- **Schema en tegels:** aanvoer, retour, buiten, compressor, debiet, vermogen en COP.
- **Koelcircuit en tellers.**
- **Melding bovenaan:** bij een storing of verbroken verbinding.

### Bediening
- **Pomp:**
  - Aan/uit, met bevestiging bij uitzetten.
  - Modus, werkstand, setpoints, en de stooklijn van de pomp zelf.
  - Alleen wat via jouw verbinding kan, wordt getoond.
  - Zonder tapwatervoeler verdwijnt het tapwater-setpoint.
- **Stooklijn:**
  - Sleep de punten bij −10 °C en 15 °C, en kies een minimale en maximale aanvoer.
  - **Traagheid buiten:** over hoeveel uur de buitentemperatuur wordt gemiddeld (0,5–6, standaard 0,5 zoals eerst). Bij radiatoren geeft 1,5–3 uur een rustiger aanvoer.
  - **Tussenpunten** bij −5, 0, 5 en 10 °C (de open rondjes): sleep er een om de lijn daar te laten knikken, dubbelklik om hem weer weg te halen. Ook in te vullen onder *Tussenpunten*; 0 = niet gebruikt. Zonder tussenpunten is het een rechte lijn, zoals eerst.
  - Staat hij aan, dan zet de webapp het aanvoersetpoint op de waarde die bij de gemiddelde buitentemperatuur hoort. Hij past het hooguit eens per paar minuten aan.
  - De stooklijn van de pomp zelf staat dan uit en komt terug als je de stooklijn van de webapp uitzet.
  - **Correcties:** wind (met het weer aan) en kamertemperatuur (met een kamersensor via MQTT).
- **Nachtstand:** tussen twee tijden Eco, met een lagere compressor- en ventilatorgrens.
- **Slimme regeling:**
  - Leert hoe je huis opwarmt en afkoelt (gebouwmodel) en stuurt de aanvoer bij op de kamertemperatuur.
  - **Meekijken** adviseert alleen; **Actief** neemt het setpoint over van de stooklijn.
  - Heeft een kamertemperatuur nodig (MQTT). Met een thermostaat-setpoint volgt hij de thermostaat, anders je eigen tijden voor comfort en nacht.
- **Fasebewaking:**
  - Wordt de stroom op de fase van de pomp te hoog, dan zet de webapp de pomp zuinig (Eco en een lage compressorgrens). Als je dat toestaat, zet hij de pomp zo nodig uit.
  - Hij geeft de pomp weer vrij als de stroom 5 minuten laag blijft.
  - Heeft de fasestroom nodig (MQTT). "Handmatig zuinig" werkt altijd.

- **Vooruitkijken (stooklijn-correcties):** met het weer aan rekent de stooklijn voor de helft met de verwachte buitentemperatuur van de komende uren.
- **Aanvoer optimaliseren op geleerde COP (slimme regeling, Gevorderd):** verlaagt de aanvoer tot de laagste waarde die bij dit weer eerder comfortabel was (hooguit 2 °C), alleen als het binnen warm genoeg is.

### Schema

Het processchema van de pomp: links de koudemiddelkring (verdamper met ventilator, compressor, economizer/EVI,
condensor en expansieventiel), rechts het verwarmingswater met pomp, bijverwarming en de woning. Bovenaan de
kerncijfers en de energiebalans (omgevingswarmte + stroom = warmte), onderaan de stooklijn met het werkpunt en
de bedrijfsstatus. De leidingen bewegen als de compressor of de waterpomp draait. Op een telefoon kun je het
schema horizontaal schuiven. Hetzelfde schema bestaat als kaart in Home Assistant (integratie vanaf 0.12).

### Grafieken
- **Temperaturen, vermogen en COP:** over 6 uur, 24 uur, 7 dagen of 30 dagen.
- **Per dag:** warmte, stroom en COP.
- **Bewaren:** de gegevens per minuut blijven 35 dagen, het dagoverzicht altijd. De webapp schrijft in blokjes van 10 minuten om de SD-kaart te sparen.

### Diagnose
- **Gezondheidscheck:** verbindingskwaliteit, waarschuwingen en storingen.
- **Rapport:** met de knop "Rapport maken", of elke maandag om 08:05 automatisch.

Onder **Inzichten** staan het weeradvies (nu verwarmen of over een paar uur zuiniger), adviezen uit het gebouwmodel (isolatie, opwarmtijd, nachtverlaging, zon, aanvoer) en wat de webapp heeft geleerd: radiatorvertraging, zuinigste aanvoer en ontdooien.

### Alle waarden
Alles wat de pomp doorgeeft, in groepen, met een zoekveld.

## 5. MQTT

MQTT heeft twee taken.

**1. Waarden binnenhalen die de pomp zelf niet heeft.** Vul per waarde het topic in; is het bericht JSON, vul dan ook de sleutel in.

| Waarde | Voor | Voorbeeld |
|---|---|---|
| Kamertemperatuur | slimme regeling, kamercorrectie | `zigbee2mqtt/Woonkamer`, sleutel `temperature` |
| Thermostaat-setpoint | slimme regeling volgt de thermostaat | |
| Stroom op de fase | fasebewaking | P1-meter, bijv. sleutel `current_l1` |
| Vermogen / energieteller pomp | nauwkeurigere COP | `zigbee2mqtt/Warmtepomp meter`, sleutel `power` / `energy` |
| Stroomprijs | prijssturing (een prijslijst in de JSON) | |
| Zonnepanelen | zonnewinst in het gebouwmodel | |

Zit een waarde alleen in Home Assistant, publiceer hem dan met de MQTT-integratie van HA (bijv. `mqtt_statestream` of een automatisering met `mqtt.publish`).

**2. De pomp doorgeven aan Home Assistant.** Met "Aanmelden bij Home Assistant" verschijnt het apparaat **Warmtepomp (webapp)** vanzelf in HA. Je krijgt dan:
- sensoren voor temperaturen, compressor, vermogen, COP en de energietellers (bruikbaar in het Energie-dashboard);
- schakelaars voor aan/uit, stooklijn, nachtstand en handmatig zuinig;
- keuzes voor modus, werkstand en slimme regeling;
- het setpoint.

| Topic | Inhoud |
|---|---|
| `warmtepomp/state` | alle waarden als JSON |
| `warmtepomp/status` | `online` / `offline` |
| `warmtepomp/set/<sleutel>` | bediening: `onoff`, `mode`, `running_mode`, `set_heating`, `curve_enabled`, `night_enabled`, `pg_manual`, `adaptive_mode` |

## 6. Op afstand

- **Zet poort 8099 niet open in je router.** Met de pagina kun je de pomp bedienen.
- **Gebruik liever:**
  - [Tailscale](https://tailscale.com): gratis, installeer het op de computer met de webapp en op je telefoon;
  - een Cloudflare Tunnel;
  - als add-on: Home Assistant Cloud (Nabu Casa) of je eigen toegang tot HA.

## 7. Problemen

| Wat je ziet | Wat te doen |
|---|---|
| "Geen verbinding met …" | Klopt het IP-adres en staat de gateway aan? Ping hem. |
| "Gateway bereikbaar, maar de pomp antwoordt niet" | Controleer A/B, baudrate (9600) en de stand van de TFT-schakelaar. |
| In het log "onvolledig antwoord … verwacht, … ontvangen" | Er praat nog een tweede programma met de pomp. Zet het andere uit. |
| Tuya: geen verbinding | Probeer protocol 3.3/3.4/3.5. Sluit andere Tuya-koppelingen. Klopt de Local key nog (die verandert na opnieuw koppelen in de app)? |
| Stooklijn doet niets | Staat de modus op verwarmen? Kijk naar de tekst onder de grafiek. |
| "Vermogen (pomp zelf) staat al … uur op …" | De pomp werkt zijn eigen vermogen, stroom en spanning alleen bij als het TFT-display is aangesloten. Lees via de andere RS485-poort met het display aan, of koppel een externe meter via MQTT (zie hierboven). |
| Bijwerken lijkt te hangen | Wacht 10 seconden; daarna `docker compose ps`. |

Het log zie je met `docker compose logs --tail 100`.
