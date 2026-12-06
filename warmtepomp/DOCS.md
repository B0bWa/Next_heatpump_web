# Warmtepomp (Next / Aurora II)

Webapp voor de Heative Next R290 (gelijk aan de Adlar Aurora II). Na het starten staat **Warmtepomp** in de zijbalk van Home Assistant.

1. Open de pagina en vul bij **Instellingen** het IP-adres van je EW11 / NE2-D11 (Modbus) of de Tuya-gegevens in.
2. Via Home Assistant hoef je geen wachtwoord in te stellen: Home Assistant heeft je al ingelogd.

**Let op:** gebruik de add-on niet tegelijk met de HA-integratie *next_heatpump_homey* of *Next_heatpump* op dezelfde gateway. Er kan maar één programma tegelijk met de pomp praten. Wil je de pomp ook als entiteiten in Home Assistant, zet dan bij Instellingen → MQTT de Home Assistant-aanmelding aan.

De volledige handleiding staat op [GitHub](https://github.com/B0bWa/Next_heatpump_web/blob/main/docs/handleiding.md).
