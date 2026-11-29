# DW_BACKEND device coverage — corpus decks

Decks in this corpus that fall inside the first coverage of the proposed Kokkos
device solver for classic dynamic wave in OpenSWMM 6
([HydroCouple/openswmm.engine#221](https://github.com/HydroCouple/openswmm.engine/issues/221),
option PR [#222](https://github.com/HydroCouple/openswmm.engine/pull/222)).
They are meant for the identity check of the device solver against the CPU solver
on real networks, not for speed tests: the largest deck has 6,779 conduits.

## Criteria

A deck is listed when it has

- `FLOW_ROUTING DYNWAVE`
- nodes: junctions and outfalls only (no `[STORAGE]`, no `[DIVIDERS]`)
- links: conduits only (no `[PUMPS]`, `[ORIFICES]`, `[WEIRS]`, `[OUTLETS]`)
- cross-sections: `CIRCULAR` or `RECT_CLOSED` only
- `SURCHARGE_METHOD` `EXTRAN` (the default) or `SLOT`
- no 2D sections

Hydrology sections (subcatchments, inflows, LID, groundwater) do not count against a deck.

## Result (scan of commit 9ee63bd, 4,540 .inp files)

| | Decks |
|---|---|
| Qualifying | 873 |
| Unique by content | 749 |
| CIRCULAR only / RECT_CLOSED only / both | 781 / 37 / 55 |
| EXTRAN / SLOT | 866 / 7 |
| 100+ conduits / 1,000+ conduits | 84 / 7 |

Largest: `SWMM5_NCIMM/6499_Nodes.inp` (6,779 conduits: 6,175 circular, 604 rect closed),
`SWMM5_NCIMM/5370_Nodes.inp` (5,374), `XPSWMM/Waipahu1.inp` (2,126),
`SWMM5_NCIMM/2079_Nodes.inp` (2,100).

## Files

- `dw_device_candidates.csv` — path, conduits, junctions, outfalls, surcharge method, shape counts; sorted by conduits
- `scan_dw_coverage.py` — the scanner. Run: `python3 scan_dw_coverage.py <corpus_root> <out.csv>`
  (its `qualifies` column does not apply the DYNWAVE and no-2D filters; the CSV here does)

## AI use

The scanner, the CSV and this README were written by Claude (Anthropic) at Bob Dickinson's
request, from a scan of the corpus .inp files. Section counts are a text parse, not an
engine run; a deck that fails to parse in OpenSWMM 6 would still be listed.
