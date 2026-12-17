# Warmtepomp (Next / Aurora II)

Webapp voor de Heative Next R290 (gelijk aan de Adlar Aurora II). Na het starten staat **Warmtepomp** in de zijbalk van Home Assistant.

1. Open de pagina en vul bij **Instellingen** het IP-adres van je EW11 / NE2-D11 (Modbus) of de Tuya-gegevens in.
2. Via Home Assistant hoef je geen wachtwoord in te stellen: Home Assistant heeft je al ingelogd.

**Samen met de HA-integratie:** met een gateway die meerdere verbindingen tegelijk aankan (bijv. een NE2-D11 met
*Modbus mode: Multi host*) kunnen de add-on en de integratie *next_heatpump_homey* naast elkaar draaien. Laat dan maar
één van de twee de pomp sturen: zet bij de add-on op het tabblad **Configuratie** de optie **Alleen uitlezen** aan.
De add-on schrijft dan nooit naar de pomp, ook niet als iemand op de pagina iets aanklikt. Met een gewone EW11
(één verbinding) kan er maar één programma tegelijk met de pomp praten.

Wil je de pomp ook als entiteiten in Home Assistant, zet dan bij Instellingen → MQTT de Home Assistant-aanmelding aan.

De volledige handleiding staat op [GitHub](https://github.com/B0bWa/Next_heatpump_web/blob/main/docs/handleiding.md).
