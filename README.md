# ezamowienia-mcp

Serwer MCP do odczytu ogłoszeń z Biuletynu Zamówień Publicznych (BZP) przez publiczne API
`https://ezamowienia.gov.pl/mo-board/api/v1` (bez klucza i rejestracji).
Zapytania są wysyłane nie częściej niż co 2 s.

BZP obejmuje zamówienia krajowe poniżej progów UE. Przetargi powyżej progów są publikowane w TED.

## Narzędzia

- `search_notices` – wyszukiwanie po dacie publikacji, typie ogłoszenia, CPV, województwie (NUTS, np. `PL14`),
  zamawiającym, rodzaju zamówienia i słowie kluczowym. Stronicowanie przez `cursor`.
- `get_notice` – jedno ogłoszenie po numerze (np. `2026/BZP 00594142/01`) z treścią jako tekst.
- `notice_stats` – liczba ogłoszeń według typu.

## Instalacja i uruchomienie

```
uv venv && uv pip install -e .
ezamowienia-mcp          # transport stdio
```

## Testy

```
uv pip install -e ".[test]"
pytest                   # BZP_LIVE=1 dodaje test na prawdziwym API
```
