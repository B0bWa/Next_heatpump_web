# Wijzigingen

## 0.5.2 — 23-12-2026

- Gezondheidscheck (kern naar next_heatpump_homey 0.12.2): ook vastgelopen fasestroom en AC-ingang
  melden, met de tip over het TFT-display.

## 0.5.1 — 23-12-2026

- Schema: T2 heet nu "verdamper" in plaats van "batterij" (kern naar next_heatpump_homey 0.12.1).

## 0.5.0 — 22-12-2026

- **Tabblad Schema**: processchema met koudemiddelkring, verwarmingscircuit en woning, kerncijfers,
  energiebalans, stooklijn met werkpunt en bedrijfsstatus. Hetzelfde schema als de HA-kaart
  (`static/next-homey-schema.js` komt via `tools/sync_core.py` uit de integratie).
- Rekenkern bijgewerkt naar next_heatpump_homey 0.12.0 (nieuwe module `schema.py`).

## 0.4.9 — 21-12-2026

- **Traagheid van de stooklijn**: instelling *Traagheid buiten (uur)* bij de stooklijn, 0,5–6 uur.
  Standaard 0,5 uur, precies zoals voorheen.
- Rekenkern bijgewerkt naar next_heatpump_homey 0.11.0.

## 0.4.8 — 21-12-2026

- Rekenkern bijgewerkt naar next_heatpump_homey 0.10.1: de waarschuwing over een vastgelopen *Vermogen (pomp zelf)*
  noemt nu de oorzaak (TFT-display niet aangesloten).
- Handleiding: die melding bij *Problemen oplossen*.

## 0.4.7 — 19-12-2026

- **Stooklijn met tussenpunten** bij −5, 0, 5 en 10 °C: in de grafiek als open rondjes (slepen = gebruiken,
  dubbelklikken = weer weg) en als invoervelden onder *Tussenpunten*. Zonder tussenpunten werkt de stooklijn
  precies als voorheen.
- Rekenkern bijgewerkt naar next_heatpump_homey 0.10.0 (634cc3b).
- Label "nu …" in de stooklijn-grafiek staat onder het punt, zodat het niet over een steunpunt valt.

## 0.4.6 — 17-12-2026

- Melding "Alleen uitlezen" bij de start is nu info in plaats van een waarschuwing.

## 0.4.5 — 17-12-2026

- Versienummer bovenaan naast "Warmtepomp" (stond alleen onderaan bij Instellingen).

## 0.4.4 — 17-12-2026

- Opgelost: in de HA-add-on (via de zijbalk, zonder wachtwoord) stond op Bediening ten onrechte "Stel eerst een
  wachtwoord in" en waren de knoppen grijs, terwijl bedienen via Home Assistant wel mag.

## 0.4.3 — 17-12-2026

- **Alleen uitlezen**: add-on-optie `read_only` (tabblad Configuratie van de add-on) of `NEXTHP_READ_ONLY=1` bij
  Docker. De webapp schrijft dan nooit naar de pomp: bediening, slimme regeling, fasebewaking en MQTT-bediening
  staan uit. Bewust niet op de webpagina zelf te wijzigen, ook niet met het wachtwoord.

## 0.4.2 — 17-12-2026

- Fasebewaking: duidelijkere logregel bij handmatig aan/uit (geen "fasestroom None A" meer).

## 0.4.1 — 17-12-2026

- Diagnose: nieuwe kaart **Logboek** met de laatste 500 meldingen van de webapp. Filter op fouten, waarschuwingen
  of alles; dezelfde melding achter elkaar telt als één regel met een teller. Vernieuwt elke 15 seconden, met
  knoppen om te wissen en als tekstbestand te downloaden.

## 0.4.0 — 08-12-2026

- Kern bijgewerkt naar next_heatpump_homey 0.8.0: weersverwachting (Open-Meteo, met de locatie uit Instellingen → Weer), vooruitkijken in de stooklijn, lerende COP met optionele optimalisatie, radiatorvertraging leren, ontdooien leren en gebouwinzichten.
- Diagnose: nieuwe kaart Inzichten. Bediening: vooruitkijken bij de stooklijn-correcties en COP-optimalisatie bij de slimme regeling.
- Opgelost: 'Warmte' in de grafieken en via MQTT was de teller (kWh) in plaats van het vermogen (kW).

## 0.3.0 — 06-12-2026

- Grafieken: temperaturen, vermogen en COP over 6 uur tot 30 dagen; warmte, stroom en COP per dag. Geschiedenis in SQLite, weggeschreven in blokken (SD-vriendelijk).
- Diagnose: gezondheidscheck en (wekelijks) rapport.
- Weer van Open-Meteo en de zonnestand, voor windcorrectie en de slimme regeling.
- MQTT: kamertemperatuur, thermostaat-setpoint, fasestroom, externe kWh-meter, stroomprijs en zonnepanelen binnenhalen; de pomp doorgeven aan Home Assistant (discovery, met bediening).
- Bediening: slimme regeling, fasebewaking en correcties voor wind en kamertemperatuur.
- Home Assistant-add-on met ingress (zijbalk).
- Handleiding (docs/handleiding.md).

## 0.2.2 — 06-12-2026
- Sneller stoppen bij bijwerken.

## 0.2.1 — 06-12-2026
- Geen tapwater-bediening zonder tapwatervoeler.

## 0.2.0 — 06-12-2026
- Bediening, grafische stooklijn en nachtstand.

## 0.1.1 — 06-12-2026
- Tuya: spanning, tapwatervoeler, Nederlandse namen.

## 0.1.0 — 02-12-2026
- Eerste versie: live overzicht, alle waarden, verbinding instellen, login.
