# Rules the app's code applies (for astrologers to review)

These rules are worked out by code in `jyotish/analysis.py`. They are **not** sent to the AI as text: the AI only receives the results ("findings") and is told to treat them as fact. If a rule here is wrong or follows a tradition you don't use, tell the developer what to change.

Houses are whole-sign houses counted from the Lagna. Kendra = 1, 4, 7, 10. Trikona = 1, 5, 9. Dusthana = 6, 8, 12.

## Planet strength (points system)

Each planet starts at 0 and gets points. Strong = 3 or more, Medium = 0 to 2, Weak = below 0.

| Factor | Points |
|---|---|
| Exalted | +3 |
| Own sign | +2 |
| Debilitated | −3 |
| Debilitation cancelled (neecha bhanga, rule below) | +2 |
| In a kendra or trikona | +1 |
| In a dusthana (6, 8, 12) | −2 |
| Combust | −2 (Mercury −1) |
| Exalted or own sign in D9 | +1 |
| Debilitated in D9 | −1 |
| Vargottama (same sign in D1 and D9) | +1 |
| With Jupiter, or aspected by Jupiter | +1 |
| With Saturn, or aspected by Saturn | −1 |

**Combustion:** within these degrees of the Sun: Moon 12°, Mars 17°, Mercury 14° (12° if retrograde), Jupiter 11°, Venus 10° (8° if retrograde), Saturn 15°.

Rahu and Ketu have no dignity rules here, so only house, vargottama and Jupiter/Saturn influence count for them.

**Neecha bhanga (cancellation of debilitation):** the lord of the sign the planet sits in, or the lord of its exaltation sign, is in a kendra from the Lagna or from the Moon.

## Yogas

Each yoga's strength comes from the planets that form it: Weak if any is weak, Strong if all are strong, otherwise Medium. Only Strong and Medium yogas are highlighted to users.

| Yoga | Rule used |
|---|---|
| Gaja Kesari | Jupiter in a kendra (1, 4, 7, 10) from the Moon |
| Budha-Aditya | Sun and Mercury in the same house. Weak if Mercury is combust |
| Pancha Mahapurusha (Ruchaka, Bhadra, Hamsa, Malavya, Sasa) | Mars, Mercury, Jupiter, Venus or Saturn in own sign or exalted, and in a kendra from the Lagna |
| Raj yoga | A kendra lord and a trikona lord (different planets) together in one house, in each other's signs, or aspecting each other. Weak if either sits in a dusthana; one step weaker if either also rules a dusthana (unless it is the Lagna lord) |
| Yogakaraka planet | One planet rules both a kendra (4, 7, 10) and a trikona (5, 9) |
| Dhana yoga | Lord of the 2nd or 11th linked (same three ways) with the lord of the 1st, 5th or 9th. Weak if either sits in a dusthana |
| Viparita Raj yoga (Harsha, Sarala, Vimala) | Lord of the 6th, 8th or 12th sits in the 6th, 8th or 12th, and is not also the Lagna lord. Always Medium |
| Chandra-Mangal | Moon and Mars in the same house |
| Kemadruma | No planet (other than Sun, Rahu, Ketu) with the Moon or in the 2nd or 12th from it. **Cancelled** if any such planet is in a kendra from the Moon, or Jupiter aspects the Moon |
| Neecha Bhanga Raj yoga | A debilitated planet whose debilitation is cancelled (rule above). Always Medium |

## Doshas

| Dosha | Rule used |
|---|---|
| Mangal dosha | Mars in the 1st, 4th, 7th, 8th or 12th house from the Lagna. **Cancelled** if Mars is in own sign or exalted, or Jupiter is with Mars or aspects it. The house from the Moon is also reported, for traditions that check it |

## Sade Sati

Saturn's transit through the 12th, 1st and 2nd sign from the natal Moon sign, using the same ayanamsa as the chart. When Saturn goes back and forth over a sign edge (retrograde), the whole span counts as one period. The app reports whether it is running now, its phase (rising, peak or setting) and the dates of the current and next period.

## Current dasha

For the mahadasha and antardasha lords: the house each sits in, the houses each rules, and its strength. Rahu and Ketu act like the lord of the sign they sit in. The relationship between the two lords counts the antardasha lord's house from the mahadasha lord's house: 1, 4, 5, 7, 9, 10 = harmonious; 2, 6, 8, 12 = friction; 3, 11 = neutral.

## Birth-time cautions

- Lagna within 2° of a sign edge: a warning that a birth time about 10 minutes off could change the Lagna, the houses and some yogas.
- Moon within 0.5° of a sign edge: a warning that the Moon sign could change.
