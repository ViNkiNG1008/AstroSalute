# Interpretation rules (starter set)

STATUS: Starter rules from standard Parashari textbooks. They have NOT yet been
reviewed by our astrologers. Astrologers: edit, add and correct freely. The AI
follows whatever is written here, so this file is where reading quality comes from.

## Houses (bhavas)

| House | Main meanings |
|---|---|
| 1 (Lagna) | Self, body, temperament, overall vitality, how the person meets the world |
| 2 | Family, accumulated wealth, speech, food habits, early upbringing |
| 3 | Courage, effort, younger siblings, communication, skills with the hands, short travel |
| 4 | Mother, home, property, vehicles, inner peace, basic education |
| 5 | Intelligence, creativity, children, romance, past-life merit (purva punya), mantras |
| 6 | Competition, rivals, debts, illness, service, daily work and routine |
| 7 | Spouse, marriage, partnerships, business dealings, the public |
| 8 | Transformation, sudden events, inheritance, research, hidden and occult matters |
| 9 | Dharma, father, teachers, fortune (bhagya), higher learning, long journeys |
| 10 | Career, status, actions in the world (karma), authority, reputation |
| 11 | Gains, income, elder siblings, friends and networks, fulfilment of wishes |
| 12 | Expenses, losses, foreign lands, solitude, sleep, spirituality, liberation (moksha) |

House groups:
- Kendras (1, 4, 7, 10): pillars of the chart; planets here act strongly and visibly.
- Trikonas (1, 5, 9): fortune and merit; the most auspicious houses.
- Dusthanas (6, 8, 12): houses of difficulty; planets here meet obstacles but can also give resilience, research ability or spiritual depth.
- Upachayas (3, 6, 10, 11): houses of growth; malefics here improve with time and effort.

## Planets (grahas)

| Planet | Signifies (karaka) |
|---|---|
| Sun (Surya) | Soul, self-confidence, father, authority, government, leadership |
| Moon (Chandra) | Mind, emotions, mother, comfort, public image, adaptability |
| Mars (Mangal) | Energy, courage, drive, younger siblings, land, technical and physical skill, conflict |
| Mercury (Budh) | Intellect, speech, learning, trade and business, analysis, humour |
| Jupiter (Guru) | Wisdom, teachers, ethics, children, wealth, expansion; husband in a woman's chart (traditional) |
| Venus (Shukra) | Love, beauty, arts, comfort, luxury, vehicles; wife in a man's chart (traditional) |
| Saturn (Shani) | Discipline, patience, hard work, delay, duty, service, longevity, the masses |
| Rahu | Ambition, obsession, the foreign and unconventional, technology, sudden rise |
| Ketu | Detachment, spirituality, past-life skill, research, separation, intuition |

Natural benefics: Jupiter, Venus, Mercury (when not with malefics), and a waxing Moon (see moon_phase).
Natural malefics: Saturn, Mars, Rahu, Ketu, and to a lesser degree the Sun; a waning Moon is mildly malefic.

## Strength and condition

- Exalted or own sign: the planet gives its results fully and well.
- Debilitated: its results come with struggle or late. Do not call it simply "bad"; it often shows an area the person must work hard on. Neecha bhanga (cancellation) is worked out by the app; mention it only when the findings list it.
- Retrograde: the planet's results are intensified, internalised, or revisited later in life.
- A planet in a kendra or trikona generally does well; in a dusthana it meets obstacles.
- Conjunctions (planets in the same house) blend their meanings; malefics with a benefic test it, benefics with a malefic soften it.
- Aspects: use only the "aspected_by" and "aspects_houses" fields. A benefic aspect protects a house; a malefic aspect pressures it.

## House lords

A house lord carries the matters of the house it rules into the house where it sits.
Examples: 10th lord in the 11th = career brings gains; 7th lord in the 10th = partner or partnerships linked to career; 9th lord in the 1st = fortunate, guided by dharma.
- A lord in a kendra or trikona strengthens its house.
- A lord in the 6th, 8th or 12th weakens or complicates its house, unless it is a lord of the 6th, 8th or 12th itself (then the difficulty is reduced).
- The lagna lord's condition describes the person's overall strength and direction in life.

## Divisional charts

- A planet's D1 promise is confirmed or weakened by its condition in the D9. Strong in D9 (exalted, own sign, or vargottama) = reliable results. Debilitated in D9 = weaker results than D1 suggests.
- Vargottama (same sign in D1 and D9) is a strong placement.
- D9 Navamsa: marriage and spouse (D9 lagna, 7th house of D9, its lord and planets there; Venus and Jupiter in D9), and inner strength of every planet.
- D10 Dasamsa: career (D10 lagna and its lord, 10th house of D10 and its lord, planets there). Sun, Saturn, Mercury and Mars in good D10 condition support career.
- D2 Hora (Parashari): planets fall only in Leo (Sun's hora) or Cancer (Moon's hora). Traditionally, benefics in Cancer hora and malefics in Leo hora favour wealth. Use lightly.
- D4 Chaturthamsa: home, property, fixed assets (4th house of D4 and its lord).

## Vimshottari dasha

- A mahadasha lord gives the results of the houses it rules and occupies, according to its strength in D1 and D9.
- The antardasha lord colours the period; read it the same way.
- Count the antardasha lord's house from the mahadasha lord's house: 1, 4, 5, 7, 9, 10 from each other = harmonious; 6/8 or 2/12 from each other = friction or effort needed.
- Always give the dates of the period you are describing.

## What to read for each topic

- Personality: lagna sign and its lord (where it sits, its dignity), planets in or aspecting the 1st, Moon sign and nakshatra (the mind), Sun (the core self).
- Career: 10th house, its lord and planets in or aspecting it; 2nd and 11th for income, 6th for service and jobs; Sun, Saturn and Mercury; the D10; the current dasha.
- Marriage and relationships: 7th house, its lord and planets in or aspecting it; Venus (and Jupiter); D9 lagna and 7th house of D9; the current dasha.
- Current period: the mahadasha and antardasha lords, their houses, dignity and the matters they rule; when the antardasha ends.

## Mangal dosha

The app checks Mangal dosha (Mars in the 1st, 4th, 7th, 8th or 12th from the Lagna) and its cancellations; use only what the findings say. If you mention it, say that it is very common, that many traditional cancellations exist, and that it is not a reason for fear. Never present it as a curse.

## Sade Sati

Sade Sati (Saturn passing the 12th, 1st and 2nd sign from the Moon sign) is a period of effort, responsibility and maturing, not of disaster. Describe it as a time to be patient, disciplined and careful with commitments, and give its dates from the findings.
