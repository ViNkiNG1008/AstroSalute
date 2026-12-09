# AstroSalute (prototype)

Birth date, time and place in, Vedic birth chart and AI reading out.

1. **Chart engine:** exact positions from the Swiss Ephemeris. No AI involved.
2. **Findings:** the code works out yogas, doshas, planet strength, Sade Sati and what the current dasha activates (`jyotish/analysis.py`, rules listed in `rules/computed_rules.md`).
3. **AI reading:** the AI reads the chart JSON plus those findings and explains them, following the interpretation rules in `rules/jyotish_rules.md`. It may not name any yoga the code did not find.

## AI reading

- Topics: personality, career (uses D10), marriage (uses D9), current dasha period, or the person's own question.
- Languages: English or Hindi.
- Model: Claude Opus 5.5 (`claude-opus-5-5`), effort `medium`. Both are set at the top of `jyotish/reading.py`.
- The AI never calculates anything. It only reads the JSON, and must cite the placement behind each statement.
- Built-in limits: no predictions of death, illness, accidents or divorce; no fear-based "dosha" talk; no pushing of paid remedies.
- If a safety filter declines a request, the API automatically retries on a fallback model (`fallbacks: "default"`).
- **`rules/jyotish_rules.md` is where reading quality comes from.** Have your astrologers edit it. No code change is needed.

### Two AI providers

| Provider | Cost | Model | Notes |
|---|---|---|---|
| Groq | Free tier (rate limited per minute and per day) | `openai/gpt-oss-120b` by default; change with `GROQ_MODEL` | Good for testing; weaker Hindi and rule-following |
| Claude | Paid, pay-as-you-go | Claude Opus 5.5 | Best quality |

Both use the same prompt, rules file and chart data; the app shows a choice above the topic.

### Turn it on

1. Get a key: free from [console.groq.com/keys](https://console.groq.com/keys), and/or paid from [platform.claude.com](https://platform.claude.com).
2. Open `.streamlit/secrets.toml` and paste it between the quotes of `GROQ_API_KEY` or `ANTHROPIC_API_KEY`. Git ignores this file, so the key never reaches GitHub.
3. Restart the app. On Streamlit Cloud, paste the same lines into the app's **Secrets** instead.

Estimated cost: roughly ₹8–15 per reading (about 8,000 input tokens and a few thousand output tokens on Opus 5.5). The instructions and rules are cached, so repeat readings cost a little less.

## What it calculates

- Sidereal zodiac (Lahiri ayanamsa by default; Raman and KP also available)
- Ascendant (lagna), 9 grahas with sign, degree, nakshatra, pada, retrograde, dignity
- Whole-sign houses, house lords and where each lord is placed
- Vimshottari mahadashas, plus the antardashas of the current one
- Divisional charts by Parashari rules: D2 Hora (wealth), D4 Chaturthamsa (property), D9 Navamsa (marriage, planet strength, vargottama), D10 Dasamsa (career)
- North Indian chart drawing for D1 and every divisional chart
- A clean JSON of the chart for the LLM (no name or other personal label in it)

## Run it on your computer

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m streamlit run app.py
```

Then open http://localhost:8501.

Run the checks:

```powershell
.venv\Scripts\python.exe -m unittest discover tests
```

## Check it against other software

Before showing this to anyone, compare a few charts with Jagannatha Hora or Drik Panchang using the same settings (Lahiri, mean node). Lagna, Moon nakshatra and dasha dates should match. If dasha dates differ by a few days, check the year length the other tool uses (this app uses 365.25 days).

## Put it online (free) for testers

1. Push this folder to a GitHub repository. `.gitignore` already keeps `.venv` and `secrets.toml` out.
2. At [share.streamlit.io](https://share.streamlit.io), create an app from that repository with `app.py` as the main file.
3. In the app's **Secrets** settings, add `APP_PASSWORD = "something"` so only your testers can use it.
4. Share the link (it looks like `your-app.streamlit.app`) on WhatsApp.

## Files

| File | What it does |
|---|---|
| `app.py` | The web page (Streamlit) |
| `jyotish/chart.py` | All astronomy and Jyotish calculations |
| `jyotish/location.py` | Place name → coordinates → timezone → UTC |
| `jyotish/analysis.py` | Rule engine: yogas, doshas, planet strength, Sade Sati, dasha activation (the AI only explains these) |
| `jyotish/render.py` | North Indian chart drawing (SVG) |
| `jyotish/reading.py` | AI reading: shared prompt, Claude and Groq calls |
| `rules/jyotish_rules.md` | Interpretation rules the AI follows (for astrologers to edit) |
| `rules/computed_rules.md` | Plain-language list of every rule the code applies (for astrologers to review) |
| `tests/` | Sanity checks (no real API calls) |

## Licensing note

pyswisseph and the Swiss Ephemeris are under the AGPL. If you run this as a public web service, you must publish your source code under the AGPL too, or buy the Swiss Ephemeris professional license from Astrodienst before going closed-source.

## Limits to know

- Birth time accuracy matters: a few minutes can change the lagna.
- Place lookup uses OpenStreetMap's free service (about 1 request per second). Fine for testing; replace before real traffic.
- Astrology is a traditional belief system, not a proven predictor. Present readings as guidance.
