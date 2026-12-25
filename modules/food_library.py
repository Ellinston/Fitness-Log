from collections import Counter

from core.models import name_key


def library(meals, entries, search=""):
    foods = {}
    for meal in meals:
        by_name = {}
        for item in meal["foods"]:
            by_name.setdefault(name_key(item["name"]), item)
        for key, item in by_name.items():
            if key not in foods:
                foods[key] = {"count": 0, "last_date": meal["date"], "latest": item, "pairings": Counter()}
            foods[key]["count"] += 1
            foods[key]["pairings"].update(other for other in by_name if other != key)

    for entry in entries:
        key = name_key(entry["name"])
        data = foods.setdefault(key, {"count": 0, "last_date": "", "latest": {}, "pairings": Counter()})
        data["entry"] = entry

    result = []
    for data in foods.values():
        latest, entry = data["latest"], data.get("entry", {})
        portion_fields = (
            "portion", "portion_g", "kcal", "kcal_min", "kcal_max", "protein_g", "carbs_g",
            "fat_g", "fiber_g", "vegetables_g",
        )
        # Keep a manually entered reference serving and its provenance together.
        reference = entry if any(field in entry for field in portion_fields) else latest
        reference_fields = (*portion_fields, "source", "confidence", "cooking_method", "venue")
        merged = {field: reference[field] for field in reference_fields if field in reference}
        for field in ("name", "id", "category", "preference", "availability", "notes"):
            if field in entry or field in latest:
                merged[field] = entry.get(field, latest.get(field))
        if name_key(search) in name_key(merged["name"]):
            merged["count"] = data["count"]
            merged["last_date"] = data["last_date"]
            common = [foods[key].get("entry", foods[key]["latest"])["name"]
                      for key, _ in data["pairings"].most_common(3)]
            merged["pairings"] = entry.get("pairings", common)
            result.append(merged)
    return sorted(result, key=lambda item: (-item["count"], name_key(item["name"])))
