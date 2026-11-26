# Providers and injuries: matching rules

Ported from the AttorneyOS provider matcher and injury de-duplication (snapshot Nov 2026).

## Two provider keys

The audit uses two different comparisons on purpose.

**Ledger key (strict).** Lowercase the name and drop everything but letters and digits.
`Bramblewood Emergency Hospital` and `Bramblewood Emergency Physicians` stay separate, because
a facility bill and its physician-group bill are separate accounts. Bills are grouped, totaled
and reconciled by this key. Spell each billing entity the same way on every row.

**Loose match.** Used only to pair bills with clinical records and to flag possible spelling
variants. Steps:

1. Replace `.`, `,` and `;` with spaces.
2. Remove a leading title: `Dr`, `Mr`, `Ms`, `Mrs`, `Prof`.
3. Remove a trailing credential after a space: MD, DO, DC, NP, PA-C, PA, RN, LPN, PhD, DPT,
   DDS, DMD, CRNA, PAC, MPH.
4. Remove one trailing facility word: ED, ER, ENT, Emergency Department/Dept/Room, Dept,
   Department, Clinic, Medical Center, Med Ctr, Hospital, Center.
5. Lowercase and collapse spaces.

Two names match when the results are equal, when every word of the shorter is in the longer
(`Dr. Kim` = `Dr. Lee Kim`), or when one is a single word equal to the other's last word
(`Anderson, MD` = `Dr. Anderson`).

Known weaknesses, kept from the source: two unrelated "Dr. Smith"s at one facility will match,
and a facility will match its physician group. That is why the loose match never merges
ledger rows; it only pairs records with bills and raises `POSSIBLE_SAME_PROVIDER`.

Change from the source: the source's credential pattern allowed no space before the
credential, so a name ending in "do" (such as "Orlando") lost its last letters. This port
requires a space.

When choosing one display name for a provider, prefer the fuller form: more words, then the
longer string (`Bramblewood Emergency Hospital ED` over `Bramblewood Emergency Hospital`;
`Dr. Lee Kim` over `Dr. Kim`).

## Injury consolidation

For the injury list in a chronology or summary. Two descriptions are the same injury when:

- they carry the same ICD-10 code (normalized: uppercase, no spaces, no trailing period, must
  start with a letter and a digit); or
- they share at least one body-part word of three or more letters (after dropping
  parenthetical notes) **and** at least half of the shorter description's key words. Key words
  ignore: acute, chronic, mild, moderate, severe, minor, post-traumatic, post, traumatic, left,
  right, bilateral, anterior, posterior, with, without, and, the, of, a, an, due, to,
  associated.

Never merge:

- a resolved or prior episode with the current injury (a 2023 neck strain is not the 2026 neck
  strain);
- opposite sides (left wrist fracture and right wrist fracture);
- descriptions that carry two different ICD-10 codes. Split them by code; an uncoded
  description joins the code group it overlaps most.

When merging, keep the most complete description (most fields filled; ties go to the earliest)
and copy in any field it lacks from the others (body part, type, severity, ICD-10 code,
pre-existing notes, surgery date and type, impairment rating). Flags such as pre-existing,
surgery required and permanent impairment carry over if any merged description has them.

Typical result: many overlapping descriptions reduce to a few distinct injuries, for example
a current strain, a degenerative imaging finding of uncertain onset, and a resolved prior
strain of the same region kept separate.
