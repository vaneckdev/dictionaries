"""Build offline dictionary packages from Wiktionary data.

Usage: python3 build.py SOURCES OUTPUT LANGUAGE   (LANGUAGE is cs, en or sk)

Expected files in SOURCES (see README.md for the download links):
  cs.gz      Czech Wiktionary, extracted by kaikki.org
  en.gz      English entries of the English Wiktionary, kaikki.org
  en-cs.gz   Czech entries of the English Wiktionary, kaikki.org
  en-sk.gz   Slovak entries of the English Wiktionary, kaikki.org
  sk.xml.bz2 Slovak Wiktionary dump from Wikimedia
"""

import bz2
import gzip
import json
import re
import sqlite3
import sys
import xml.etree.ElementTree as ElementTree
from collections import defaultdict
from itertools import batched
from multiprocessing import Pool
from os.path import commonprefix
from pathlib import Path

# Raise the number of a language with every release of its package. Apps compare it
# with versions.json to find out that their package is old.
VERSIONS = {"cs": 3, "sk": 2, "en": 2}
MAX_SENSES = 6
SKIPPED_PARTS = {
    "character", "symbol", "punct", "suffix", "prefix", "infix", "interfix",
    "circumfix", "combining_form", "affix",
}
ABBREVIATION_TAGS = {"abbreviation", "initialism", "acronym", "clipping", "contraction"}
# Form-of senses that explain a word of its own, not an inflected form.
DERIVED_TAGS = {"diminutive", "augmentative", "feminine-equivalent", "endearing"}
# Words around a form in conjugation tables, such as "dívala se" or "bol som".
HELPER_WORDS = {
    "cs": {"se", "si", "jsem", "jsi", "je", "jsme", "jste", "jsou", "by", "bych",
           "bys", "bychom", "byste", "budu", "budeš", "bude", "budeme", "budete",
           "budou"},
    "sk": {"sa", "si", "som", "je", "sme", "ste", "sú", "by", "budem", "budeš",
           "bude", "budeme", "budete", "budú"},
    "en": set(),
}
# Row labels and declension patterns that the Slovak tables list among the forms.
TABLE_LABELS = {
    "nominative", "genitive", "dative", "accusative", "locative", "instrumental",
    "vocative", "virile", "nonvirile", "singular", "plural", "dok", "nedok", "chlap", "hrdina", "dub", "stroj",
    "žena", "ulica", "dlaň", "kosť", "gazdiná", "mesto", "srdce", "vysvedčenie",
    "dievča",
}
SURNAME = re.compile(r"\b(surname|given name|příjmení|priezvisko)\b")
SLOVAK_PARTS = {
    "Podstatné meno": "noun", "Prídavné meno": "adj", "Sloveso": "verb",
    "Príslovka": "adv", "Zámeno": "pron", "Číslovka": "num", "Predložka": "prep",
    "Spojka": "conj", "Častica": "particle", "Citoslovce": "intj",
    "Skratka": "abbrev", "Slovné spojenie": "phrase", "Idióm": "phrase",
    "Fráza": "phrase", "Príslovie": "proverb",
}


def is_word(text):
    return bool(re.match(r"[^\W\d_]", text)) and not re.search(
        r"[\d|{}<>/=:\u0370-\u1dff\u2c00-\ua7ff\U00010000-\U0010ffff]", text
    )


def core_form(form, language):
    """Return the one inflected word of a form, or None when there is not one."""
    words = [w for w in form.split() if w.lower() not in HELPER_WORDS[language]]
    return words[0] if len(words) == 1 and is_word(words[0]) else None


def respell(word, variant, forms):
    """Inflect another spelling of a word: "amplión, ampliónech" and "amplion" give "amplionech"."""
    start = len(commonprefix([word, variant]))
    end = len(commonprefix([word[start:][::-1], variant[start:][::-1]]))
    if not end or " " in variant:
        return []
    stem, new_stem = word[:len(word) - end], variant[:len(variant) - end]
    return [new_stem + form[len(stem):] for form in forms if form.startswith(stem)]


def parse_line(line, language):
    entry = json.loads(line)
    word, part = entry.get("word"), entry.get("pos")
    if entry.get("lang_code") != language or part in SKIPPED_PARTS:
        return None
    if not word or not is_word(word) or (part == "name" and " " in word):
        return None
    glosses, targets = [], []
    for sense in entry.get("senses", []):
        tags = set(sense.get("tags", []))
        bases = sense.get("form_of") if not DERIVED_TAGS & tags else None
        if not bases and not ABBREVIATION_TAGS & tags:
            bases = sense.get("alt_of")
        if bases:
            if part != "phrase":
                targets += [base["word"] for base in bases if base.get("word")]
        elif sense.get("glosses"):
            # A sub-meaning follows its parent, which it often refers to ("Such a tool").
            for text in sense["glosses"]:
                gloss = re.sub(r"\[\[(?:[^\]|]*\|)?|\]\]?", "", text).strip()
                if gloss and not SURNAME.search(gloss):
                    glosses.append(gloss)
    forms = [
        form["form"]
        for form in entry.get("forms", [])
        if not {"table-tags", "inflection-template", "class", "romanization"}
        & set(form.get("tags", []))
    ]
    respelled = [
        variant_form
        for form in entry.get("forms", [])
        if "alternative" in form.get("tags", [])
        for variant_form in respell(word, form["form"], forms)
    ]
    return word, part, glosses, forms, targets, respelled


def parse_lines(job):
    lines, language = job
    return [entry for line in lines if (entry := parse_line(line, language))]


def read_extract(path, language):
    with gzip.open(path, "rb") as file, Pool(8) as pool:
        jobs = ((lines, language) for lines in batched(file, 2000))
        for entries in pool.imap(parse_lines, jobs):
            yield from entries


def plain_text(wikitext):
    text = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<!--.*?-->", "", wikitext)
    text = re.sub(r"\{\{Význam\|((?:[^{}]|\{\{[^{}]*\}\})*)\}\}", r"\1", text)
    text = re.sub(r"\{\{Odkaz\|sk\|([^{}|]+)[^{}]*\}\}", r"\1", text)
    text = re.sub(r"\{\{[^{}]*\}\}|\{\{.*", "", text)
    text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)
    text = re.sub(r"'{2,}|<[^>]+>", "", text)
    return re.sub(r"\s+", " ", text).strip(" ;,")


def slovak_parts(text):
    """Split a Slovak entry by part of speech; some pages leave the part out."""
    parts = [["other", ""]]
    pieces = re.split(r"^={3,5}([^=].*?)={3,5} *$", text, flags=re.M)
    for heading, body in zip(pieces[1::2], pieces[2::2]):
        name = re.sub(r"\(.*", "", heading).strip()
        if name in SLOVAK_PARTS:
            parts.append([SLOVAK_PARTS[name], body])
        elif name in {"Význam", "Skloňovanie", "Časovanie"}:
            parts[-1][1] += body
    return parts


def read_slovak_dump(path):
    for _, element in ElementTree.iterparse(bz2.open(path)):
        if not element.tag.endswith("}page"):
            continue
        word = element.find("{*}title").text
        text = element.find("{*}revision/{*}text").text or ""
        is_article = element.find("{*}ns").text == "0"
        element.clear()
        slovak = re.search(
            r"^== *Slovenčina *== *$(.*?)(?=^==[^=]|\Z)", text, re.M | re.S
        )
        if not is_article or not slovak or not is_word(word):
            continue
        for part, body in slovak_parts(slovak[1]):
            glosses, targets = [], []
            for line in re.findall(r"^#+ *([^*:#\s].*)$", body, re.M):
                base = re.search(
                    r"^''.*(?:mena|slovesa|zámena|číslovky)\b.*?"
                    r"(?:\[\[([^\]|#]+)|\{\{Odkaz\|sk\|([^}|]+))",
                    line,
                )
                if base:
                    targets.append(base[1] or base[2])
                elif (gloss := plain_text(line)) and not SURNAME.search(gloss):
                    glosses.append(gloss)
            forms = []
            for table in re.findall(r"^\{\{[^{}|]+\(sk\)\s*\|([^{}]*)\}\}", body, re.M):
                for value in re.findall(r"= *([^|\n]+)", table):
                    forms += re.split(r"[,/]", plain_text(value))
            yield word, part, glosses, [f.strip() for f in forms], targets, []


class Dictionary:
    def __init__(self, language):
        self.language = language
        self.senses = defaultdict(list)
        self.gloss_language = {}
        self.links = set()
        # Used only for forms that no word has as its own.
        self.fallback_links = set()

    def add(self, entries, gloss_language):
        """Add entries; meanings only for words that have none yet."""
        known = {word for word, _ in self.senses}
        for word, part, glosses, forms, targets, respelled in entries:
            if glosses and word not in known:
                senses = self.senses[word, part]
                senses += [g for g in dict.fromkeys(glosses) if g not in senses]
                self.gloss_language[word, part] = gloss_language
            if core_form(word, self.language):
                own_forms = set(self.inflections(word, part, forms))
                self.links |= {(form, word, part) for form in own_forms}
                self.fallback_links |= {
                    (form, target, part) for form in own_forms for target in targets
                }
                self.fallback_links |= {
                    (form, word, part)
                    for form in self.inflections(word, part, respelled)
                }
            for target in targets:
                self.links.add((word.lower(), target, part))

    def inflections(self, word, part, forms):
        for form in forms:
            core = core_form(form, self.language)
            # "bůhvíco" lists its pieces "bůh" and "ví" among the forms.
            is_piece = part in {"pron", "adv", "num"} and form in word
            if core and core not in TABLE_LABELS and not is_piece:
                yield core.lower()

    def write(self, path, sources):
        path.unlink(missing_ok=True)
        database = sqlite3.connect(path)
        database.executescript(
            """
            CREATE TABLE info (key TEXT PRIMARY KEY, value TEXT) WITHOUT ROWID;
            CREATE TABLE entries (
              id INTEGER PRIMARY KEY,
              word TEXT NOT NULL,
              part TEXT NOT NULL,
              gloss_language TEXT NOT NULL,
              senses TEXT NOT NULL
            );
            CREATE TABLE forms (
              form TEXT NOT NULL,
              rank INTEGER NOT NULL,
              entry_id INTEGER NOT NULL,
              PRIMARY KEY (form, rank DESC, entry_id)
            ) WITHOUT ROWID;
            """
        )
        # Words with more meanings are the more common ones, so they come first
        # ("went" leads to "go"); a word looked up in its base form gets a head start.
        ids = defaultdict(dict)
        rows, keys = [], {}
        for number, ((word, part), senses) in enumerate(sorted(self.senses.items()), 1):
            rows.append((number, word, part, self.gloss_language[word, part],
                         json.dumps(senses[:MAX_SENSES], ensure_ascii=False)))
            for key in {word.lower(), (core_form(word, self.language) or word).lower()}:
                ids[key][number] = part
                keys[key, number] = len(senses) * 3
        # Czech words explained only in English step aside for Czech explanations. The
        # Slovak Wiktionary is too small for that, so there all words count the same.
        main = {row[0] for row in rows if self.language != "cs" or row[3] == "cs"}
        for links in self.links, self.fallback_links:
            known = set()
            if links is self.fallback_links:
                known = {form for form, number in keys if number in main}
            for form, target, part in links:
                if form in known:
                    continue
                matches = ids.get(target.lower(), {})
                same_part = [n for n, p in matches.items() if p == part]
                for number in same_part or matches:
                    keys.setdefault((form, number), len(self.senses[rows[number - 1][1:3]]))
        explained = {form for form, number in keys if number in main}
        keys = {
            (form, number): rank
            for (form, number), rank in keys.items()
            if number in main
            or form not in explained
            or form == rows[number - 1][1].lower()
        }
        database.executemany("INSERT INTO entries VALUES (?, ?, ?, ?, ?)", rows)
        database.executemany(
            "INSERT INTO forms VALUES (?, ?, ?)",
            sorted((form, rank, n) for (form, n), rank in keys.items()),
        )
        database.executemany("INSERT INTO info VALUES (?, ?)", [
            ("language", self.language),
            ("format", "1"),
            ("version", str(VERSIONS[self.language])),
            ("sources", sources),
            ("license", "CC BY-SA 4.0"),
            ("license_url", "https://creativecommons.org/licenses/by-sa/4.0/"),
        ])
        database.commit()
        database.execute("VACUUM")
        database.close()
        print(path.name, "entries", len(rows), "forms", len(keys))


def main():
    sources, output, language = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    dictionary = Dictionary(language)
    if language == "cs":
        dictionary.add(read_extract(sources / "cs.gz", "cs"), "cs")
        dictionary.add(read_extract(sources / "en-cs.gz", "cs"), "en")
        credits = "Wikislovník (cs.wiktionary.org), Wiktionary (en.wiktionary.org)"
    elif language == "sk":
        dictionary.add(read_slovak_dump(sources / "sk.xml.bz2"), "sk")
        dictionary.add(read_extract(sources / "cs.gz", "sk"), "cs")
        dictionary.add(read_extract(sources / "en-sk.gz", "sk"), "en")
        credits = (
            "Wikislovník (sk.wiktionary.org), Wikislovník (cs.wiktionary.org), "
            "Wiktionary (en.wiktionary.org)"
        )
    else:
        dictionary.add(read_extract(sources / "en.gz", "en"), "en")
        credits = "Wiktionary (en.wiktionary.org)"
    output.mkdir(exist_ok=True)
    dictionary.write(output / f"{language}.sqlite", credits)
    (output / "versions.json").write_text(json.dumps(VERSIONS))


if __name__ == "__main__":
    main()
