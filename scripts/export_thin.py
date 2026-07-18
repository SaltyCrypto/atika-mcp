#!/usr/bin/env python3
"""Export the THIN public dataset for the Atika MCP server.

Reads the three shipped app seed DBs (Greece, Israel, Italy) and writes
data/sites.json + data/stats.json.

Share-thin policy (same doctrine as saunasto-mcp):
  INCLUDED  name (EN preferred), local name, country, kind, type, era,
            region + locality (coarse), a short teaser line, notable flag,
            canonical atika.app URL (Italy per-site pages when they exist).
  EXCLUDED  lat/lng, geohash, elevation, opening hours, entry fees, full
            descriptions, images, excavation data, enrichment payloads.
Israel honeytokens (id LIKE 'ht-%') are excluded entirely.
"""
import json
import re
import sqlite3
import unicodedata
from collections import Counter
from pathlib import Path

HOME = Path.home()
GREECE = HOME / "Documents/GreekExplorer/GreekExplorer/Resources"
ISRAEL = HOME / "Projects/IsraelExplorer/IsraelExplorer/Resources/inad-seed.sqlite"
ITALY_PINS = HOME / "Projects/italy-explorer/ItalyExplorer/Resources/pin-layer.sqlite"
ITALY_DETAIL = HOME / "Projects/italy-explorer/ItalyExplorer/Resources/core-detail.sqlite"
ITALY_SITEMAP = HOME / "Documents/GreekExplorer/marketing/landing-pages/italy-sitemap-urls.txt"
OUT = Path(__file__).resolve().parent.parent / "data"

TEASER_LEN = 200

ITALY_ERA = {0: "Etruscan", 1: "Magna Graecia", 2: "Roman", 3: "Early Christian",
             4: "Byzantine", 5: "Norman", 6: "Medieval", 7: "Renaissance",
             8: "Baroque", 9: "Modern", 10: None, 11: None}
ITALY_TYPE = {0: "fortress", 1: "tower", 2: "church", 3: "monastery", 4: "mosque",
              5: "synagogue", 6: "amphitheater", 7: "temple", 8: "villa",
              9: "palazzo", 10: "aqueduct", 11: "bridge", 12: "tomb",
              13: "archaeological site", 14: "museum", 15: "fountain", 16: "gate",
              17: "thermal baths", 18: "borgo", 19: "site", 20: "artwork"}
ITALY_REGION = {1: "Piemonte", 2: "Valle d'Aosta", 3: "Lombardia",
                4: "Trentino-Alto Adige", 5: "Veneto", 6: "Friuli Venezia Giulia",
                7: "Liguria", 8: "Emilia-Romagna", 9: "Toscana", 10: "Umbria",
                11: "Marche", 12: "Lazio", 13: "Abruzzo", 14: "Molise",
                15: "Campania", 16: "Puglia", 17: "Basilicata", 18: "Calabria",
                19: "Sicilia", 20: "Sardegna"}


def teaser(s):
    s = (s or "").strip().replace("\n", " ")
    if not s:
        return None
    if len(s) <= TEASER_LEN:
        return s
    cut = s[:TEASER_LEN].rsplit(" ", 1)[0]
    return cut + "…"


def italy_slug(name, pin_id):
    # mirrors generate_italy.py: slugify(name_en or name_it, alnum(id)[-6:])
    suffix = re.sub(r"[^A-Za-z0-9]", "", pin_id)[-6:]
    s = unicodedata.normalize("NFKD", name or "site").encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()[:60] or "site"
    return f"{s}-{suffix}"


def rows(db, sql):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    return con.execute(sql).fetchall()


def main():
    sites = []

    # ---- Greece: monuments + beaches + islands ----
    for r in rows(GREECE / "castles-seed.sqlite",
                  """SELECT id, name_en, name_el, name_default, castle_type, primary_era,
                            region, prefecture, municipality, nearest_town,
                            short_desc_en, rarity_score
                     FROM castles"""):
        sites.append({
            "id": f"gr-{r['id']}",
            "country": "Greece", "kind": "monument",
            "name": r["name_en"] or r["name_default"] or r["name_el"],
            "name_local": r["name_el"],
            "type": r["castle_type"],
            "era": None if (r["primary_era"] or "unknown") == "unknown" else r["primary_era"],
            "region": r["region"] or r["prefecture"],
            "locality": r["municipality"] or r["nearest_town"],
            "teaser": teaser(r["short_desc_en"]),
            "notable": (r["rarity_score"] or 0) >= 4,
            "url": "https://atika.app/greece/",
        })
    for r in rows(GREECE / "beaches-seed.sqlite",
                  """SELECT id, name_en, name_el, name_default, beach_type, blue_flag,
                            region, island, short_desc_en FROM beaches"""):
        sites.append({
            "id": f"gr-beach-{r['id']}",
            "country": "Greece", "kind": "beach",
            "name": r["name_en"] or r["name_default"] or r["name_el"],
            "name_local": r["name_el"],
            "type": (r["beach_type"] or "beach"),
            "era": None,
            "region": r["region"],
            "locality": r["island"],
            "teaser": teaser(r["short_desc_en"]),
            "notable": bool(r["blue_flag"]),
            "url": "https://atika.app/greece/",
        })
    for r in rows(GREECE / "islands-seed.sqlite",
                  """SELECT id, name_en, name_el, name_default, island_type, island_group,
                            admin_region, inhabited, short_desc_en FROM islands"""):
        sites.append({
            "id": f"gr-island-{r['id']}",
            "country": "Greece", "kind": "island",
            "name": r["name_en"] or r["name_default"] or r["name_el"],
            "name_local": r["name_el"],
            "type": (r["island_type"] or "island"),
            "era": None,
            "region": r["admin_region"],
            "locality": r["island_group"],
            "teaser": teaser(r["short_desc_en"]),
            "notable": bool(r["inhabited"]),
            "url": "https://atika.app/greece/",
        })

    # ---- Israel (honeytokens excluded) ----
    for r in rows(ISRAEL,
                  """SELECT id, name_en, name_he, site_type, primary_era, region, district,
                            short_desc_en, rarity_score
                     FROM sites WHERE id NOT LIKE 'ht-%'"""):
        sites.append({
            "id": f"il-{r['id']}",
            "country": "Israel", "kind": "site",
            "name": r["name_en"] or r["name_he"],
            "name_local": r["name_he"],
            "type": r["site_type"],
            "era": None if (r["primary_era"] or "unknown") == "unknown" else r["primary_era"],
            "region": r["district"] or r["region"],
            "locality": r["region"],
            "teaser": teaser(r["short_desc_en"]),
            "notable": (r["rarity_score"] or 0) >= 4,
            "url": "https://atika.app/israel/",
        })

    # ---- Italy: pins joined to enriched details; artworks excluded ----
    live_slugs = set()
    if ITALY_SITEMAP.exists():
        for line in ITALY_SITEMAP.read_text().splitlines():
            m = re.match(r"https://atika\.app/italy/sites/([^/]+)/", line.strip())
            if m:
                live_slugs.add(m.group(1))

    detail = {}
    for r in rows(ITALY_DETAIL,
                  """SELECT site_id, region, province, municipality, nearest_town,
                            short_desc_en, short_desc_it FROM details"""):
        detail[r["site_id"]] = r

    for r in rows(ITALY_PINS,
                  """SELECT id, name_en, name_it, site_type, primary_era, region_code,
                            rarity_score FROM pins WHERE site_type != 20"""):
        d = detail.get(r["id"])
        name = r["name_en"] or r["name_it"]
        slug = italy_slug(name, r["id"])
        has_page = slug in live_slugs
        sites.append({
            "id": f"it-{r['id']}",
            "country": "Italy", "kind": "site",
            "name": name,
            "name_local": r["name_it"],
            "type": ITALY_TYPE.get(r["site_type"], "site"),
            "era": ITALY_ERA.get(r["primary_era"]),
            "region": (d["region"] if d and d["region"] else ITALY_REGION.get(r["region_code"])),
            "locality": (d["municipality"] or d["nearest_town"]) if d else None,
            "teaser": teaser(d["short_desc_en"] or d["short_desc_it"]) if d else None,
            "notable": (r["rarity_score"] or 0) >= 4,
            "url": f"https://atika.app/italy/sites/{slug}/" if has_page else "https://atika.app/italy/",
            **({"has_page": True} if has_page else {}),
        })

    by_country = Counter(s["country"] for s in sites)
    by_kind = Counter((s["country"], s["kind"]) for s in sites)
    region_counter = Counter(
        (s["region"], s["country"]) for s in sites if s["region"]
    )
    era_counter = Counter(
        (s["era"], s["country"]) for s in sites if s["era"]
    )
    stats = {
        "total_sites": len(sites),
        "by_country": dict(by_country),
        "by_country_kind": {f"{c} {k}": n for (c, k), n in by_kind.most_common()},
        "with_teaser": sum(1 for s in sites if s["teaser"]),
        "italy_pages": sum(1 for s in sites if s.get("has_page")),
        "top_regions": [
            {"region": g, "country": c, "sites": n}
            for (g, c), n in region_counter.most_common(60)
        ],
        "eras": [
            {"era": e, "country": c, "sites": n}
            for (e, c), n in era_counter.most_common(40)
        ],
    }

    OUT.mkdir(exist_ok=True)
    (OUT / "sites.json").write_text(json.dumps(sites, ensure_ascii=False))
    (OUT / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2))
    mb = (OUT / "sites.json").stat().st_size / 1e6
    print(f"exported {len(sites)} sites ({mb:.1f} MB): {dict(by_country)}; "
          f"{stats['italy_pages']} Italy pages, {stats['with_teaser']} teasers")


if __name__ == "__main__":
    main()
