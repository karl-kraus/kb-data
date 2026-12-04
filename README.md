# kb-data

A Karl Kraus bibliography, based on S.P. Scheichl's "Kommentierte Auswahlbibliographie" (KAB)

Run `uv run python src/enrich_listperson.py` from the repository root to
generate `data/indices/enriched_listperson.xml` from the person and place
indices and `gnd_data/gnd.json`. Missing GND records are fetched and added to
the cache. Depictions are included as TEI figures with their publisher and
thumbnail URL. Place coordinates come from GND point geometries, falling back to
the matching place index entry; other GND geometries are not converted.
Settlements absent from the place index receive `#kab-place-<name-slug>` keys,
with numeric suffixes for collisions. The same GND place reuses its key; these
generated keys do not create entries in the place index.
