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
Honeytokens (canary rows, id LIKE 'ht-%') are excluded entirely from every
seed: Greek castles/beaches/islands and Israel sites. Italy pins carry none
today; the same filter guards them anyway.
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


BOUNDS = Path(__file__).resolve().parent / "boundaries"

GREEK_REGION_EN = {
    "Agion Oros": "Mount Athos",
    "Anatolikis Makedonias kai Thrakis": "Eastern Macedonia and Thrace",
    "Attikis": "Attica",
    "Dytikis Elladas": "Western Greece",
    "Dytikis Makedonias": "Western Macedonia",
    "Ionion Nison": "Ionian Islands",
    "Ipeiroy": "Epirus",
    "Kentrikis Makedonias": "Central Macedonia",
    "Kritis": "Crete",
    "Notioy Aigaioy": "South Aegean",
    "Peloponnisoy": "Peloponnese",
    "Stereas Elladas": "Central Greece",
    "Thessalias": "Thessaly",
    "Voreioy Aigaioy": "North Aegean",
}

ISRAEL_REGION_EN = {
    "הר הנגב, מדבר יהודה והערבה": "Negev Highlands, Judean Desert and Arava",
    "באר שבע": "Beer Sheva",
    "אשקלון": "Ashkelon",
    "ירושלים": "Jerusalem",
    "גליל תחתון והעמקים": "Lower Galilee and the Valleys",
    "גליל מזרחי": "Eastern Galilee",
    "יהודה": "Judea",
    "המרכז": "Central Israel",
    "חיפה": "Haifa",
    "גליל מערבי": "Western Galilee",
    "גולן": "Golan",
    "תל אביב": "Tel Aviv",
    "ים": "Mediterranean Sea",
    "כנרת": "Sea of Galilee",
    "Jerusalem": "Jerusalem",
}


class RegionIndex:
    """Point-in-polygon lookup over a GeoJSON FeatureCollection.
    Ray-cast with per-ring bounding-box precheck; coordinates are used
    ONLY here at export time, never shipped."""

    def __init__(self, path, name_of):
        feats = json.loads(Path(path).read_text())["features"]
        self.entries = []  # (name, [(bbox, ring), ...]) outer rings only
        for f in feats:
            g = f["geometry"]
            polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
            rings = []
            for poly in polys:
                ring = poly[0]
                xs = [p[0] for p in ring]; ys = [p[1] for p in ring]
                rings.append(((min(xs), min(ys), max(xs), max(ys)), ring))
            self.entries.append((name_of(f["properties"]), rings))

    @staticmethod
    def _inside(lng, lat, ring):
        inside = False
        j = len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i][0], ring[i][1]
            xj, yj = ring[j][0], ring[j][1]
            if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / (yj - yi) + xi:
                inside = not inside
            j = i
        return inside

    def lookup(self, lat, lng):
        if lat is None or lng is None:
            return None
        for name, rings in self.entries:
            for (x0, y0, x1, y1), ring in rings:
                if x0 <= lng <= x1 and y0 <= lat <= y1 and self._inside(lng, lat, ring):
                    return name
        return None

    def locate(self, lat, lng, cap_deg=0.15):
        """lookup(), then fall back to the nearest region within cap_deg
        (~15 km). Rescues coastal/offshore points whose coords sit just
        outside the simplified coastline; anything farther stays None."""
        hit = self.lookup(lat, lng)
        if hit or lat is None or lng is None:
            return hit
        best, best_d = None, cap_deg
        for name, rings in self.entries:
            for (x0, y0, x1, y1), ring in rings:
                dx = max(x0 - lng, 0, lng - x1)
                dy = max(y0 - lat, 0, lat - y1)
                if (dx * dx + dy * dy) ** 0.5 > best_d:
                    continue
                for i in range(0, len(ring), 4):
                    px, py = ring[i][0], ring[i][1]
                    d = ((px - lng) ** 2 + (py - lat) ** 2) ** 0.5
                    if d < best_d:
                        best_d, best = d, name
        return best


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
    greece_idx = RegionIndex(BOUNDS / "GRC2.geojson",
                             lambda pr: GREEK_REGION_EN.get(pr["shapeName"], pr["shapeName"]))
    italy_idx = RegionIndex(BOUNDS / "ITA_regions.geojson", lambda pr: pr["reg_name"])
    sites = []

    # ---- Greece: monuments + beaches + islands (honeytokens excluded) ----
    for r in rows(GREECE / "castles-seed.sqlite",
                  """SELECT id, name_en, name_el, name_default, castle_type, primary_era,
                            region, prefecture, municipality, nearest_town,
                            short_desc_en, rarity_score, latitude, longitude
                     FROM castles WHERE CAST(id AS TEXT) NOT LIKE 'ht-%'"""):
        sites.append({
            "id": f"gr-{r['id']}",
            "country": "Greece", "kind": "monument",
            "name": r["name_en"] or r["name_default"] or r["name_el"],
            "name_local": r["name_el"],
            "type": r["castle_type"],
            "era": None if (r["primary_era"] or "unknown") == "unknown" else r["primary_era"],
            "region": greece_idx.locate(r["latitude"], r["longitude"]) or r["region"] or r["prefecture"],
            "locality": r["municipality"] or r["nearest_town"] or r["region"],
            "teaser": teaser(r["short_desc_en"]),
            "notable": (r["rarity_score"] or 0) >= 4,
            "url": "https://atika.app/greece/",
        })
    for r in rows(GREECE / "beaches-seed.sqlite",
                  """SELECT id, name_en, name_el, name_default, beach_type, blue_flag,
                            region, island, short_desc_en, latitude, longitude
                     FROM beaches WHERE CAST(id AS TEXT) NOT LIKE 'ht-%'"""):
        sites.append({
            "id": f"gr-beach-{r['id']}",
            "country": "Greece", "kind": "beach",
            "name": r["name_en"] or r["name_default"] or r["name_el"],
            "name_local": r["name_el"],
            "type": (r["beach_type"] or "beach"),
            "era": None,
            "region": greece_idx.locate(r["latitude"], r["longitude"]) or r["region"],
            "locality": r["island"] or r["region"],
            "teaser": teaser(r["short_desc_en"]),
            "notable": bool(r["blue_flag"]),
            "url": "https://atika.app/greece/",
        })
    for r in rows(GREECE / "islands-seed.sqlite",
                  """SELECT id, name_en, name_el, name_default, island_type, island_group,
                            admin_region, inhabited, short_desc_en, latitude, longitude
                     FROM islands WHERE CAST(id AS TEXT) NOT LIKE 'ht-%'"""):
        sites.append({
            "id": f"gr-island-{r['id']}",
            "country": "Greece", "kind": "island",
            "name": r["name_en"] or r["name_default"] or r["name_el"],
            "name_local": r["name_el"],
            "type": (r["island_type"] or "island"),
            "era": None,
            "region": greece_idx.locate(r["latitude"], r["longitude"]) or r["admin_region"],
            "locality": r["island_group"] or r["admin_region"],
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
            "region": ISRAEL_REGION_EN.get(r["region"] or "", None) or r["district"] or r["region"],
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

    foreign = 0
    detail = {}
    for r in rows(ITALY_DETAIL,
                  """SELECT site_id, region, province, municipality, nearest_town,
                            short_desc_en, short_desc_it FROM details"""):
        detail[r["site_id"]] = r

    for r in rows(ITALY_PINS,
                  """SELECT id, name_en, name_it, site_type, primary_era, region_code,
                            rarity_score, latitude, longitude FROM pins
                     WHERE site_type != 20 AND CAST(id AS TEXT) NOT LIKE 'ht-%'"""):
        d = detail.get(r["id"])
        # honest-numbers: the pin layer ships ~17k OSM/Pleiades/DARE points
        # that lie OUTSIDE Italy (Tunisia, Slovenia, Austria...). The app may
        # show them as context; the MCP index must not call them Italian.
        region = italy_idx.locate(r["latitude"], r["longitude"])
        if region is None:
            foreign += 1
            continue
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
            "region": region,
            "locality": (d["municipality"] or d["nearest_town"]) if d else None,
            "teaser": teaser(d["short_desc_en"] or d["short_desc_it"]) if d else None,
            "notable": (r["rarity_score"] or 0) >= 4,
            "url": f"https://atika.app/italy/sites/{slug}/" if has_page else "https://atika.app/italy/",
            **({"has_page": True} if has_page else {}),
        })

    for s in sites:
        if not s["region"]:
            s["region"] = None
        if not s["locality"]:
            s["locality"] = None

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
        "italy_foreign_context_pins_excluded": foreign,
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
