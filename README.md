# Offline dictionaries

Monolingual dictionaries for apps, one SQLite file per language, made from
[Wiktionary](https://www.wiktionary.org/). Download them from
[Releases](https://github.com/vaneckdev/dictionaries/releases).

| File | Language | Entries | Explanations |
| --- | --- | --- | --- |
| `cs.sqlite.gz` | Czech | 64,801 | Czech, otherwise English |
| `en.sqlite.gz` | English | 739,438 | English |
| `sk.sqlite.gz` | Slovak | 15,480 | Slovak, otherwise Czech or English |

`build.py` creates the files. It uses only the Python 3.12+ standard library.

## Sources

| File | Link |
| --- | --- |
| `cs.gz` | https://kaikki.org/dictionary/downloads/cs/cs-extract.jsonl.gz |
| `en.gz` | https://kaikki.org/dictionary/English/kaikki.org-dictionary-English.jsonl.gz |
| `en-cs.gz` | https://kaikki.org/dictionary/Czech/kaikki.org-dictionary-Czech.jsonl.gz |
| `en-sk.gz` | https://kaikki.org/dictionary/Slovak/kaikki.org-dictionary-Slovak.jsonl.gz |
| `sk.xml.bz2` | https://dumps.wikimedia.org/skwiktionary/latest/skwiktionary-latest-pages-articles.xml.bz2 |

## Build

    python3 build.py SOURCES packages cs
    python3 build.py SOURCES packages sk
    python3 build.py SOURCES packages en

## Tables

- `entries`: `word`, `part` (of speech), `gloss_language`, `senses` (JSON array, at most 6)
- `forms`: lower-case `form` → `entry_id`; a higher `rank` is the more likely word
- `info`: language, format, package version, sources and licence

Lookup:

    SELECT word, part, gloss_language, senses
    FROM forms JOIN entries ON entries.id = entry_id
    WHERE form = ? ORDER BY rank DESC, entry_id

When a Czech or Slovak word starting with "ne" is not found, look it up again without "ne".

## Updates

Release `v1` always holds the newest packages of format 1. Its `versions.json` maps each
language to the version of its package, the same number as `version` in `info` (packages
without one are version 1). To release a change, raise the number in `VERSIONS` in `build.py`,
build, replace the packages in the release and `versions.json` last.

## Licence

The dictionaries contain text from Wiktionary by its contributors, available under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), and are shared under the
same licence. The text was changed: entries were selected, shortened and converted to SQLite.

- Czech: [cs.wiktionary.org](https://cs.wiktionary.org/), word forms and some explanations from
  [en.wiktionary.org](https://en.wiktionary.org/)
- English: [en.wiktionary.org](https://en.wiktionary.org/)
- Slovak: [sk.wiktionary.org](https://sk.wiktionary.org/),
  [cs.wiktionary.org](https://cs.wiktionary.org/), [en.wiktionary.org](https://en.wiktionary.org/)

The Czech and English data were extracted by [Wiktextract](https://github.com/tatuylonen/wiktextract)
(Tatu Ylonen, LREC 2022) and downloaded from [kaikki.org](https://kaikki.org/).

An app that uses the files must name Wiktionary as the source, link the licence and say that
the text was changed.
