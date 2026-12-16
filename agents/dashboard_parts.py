SYSTEMS = ["water", "electricity", "temperature", "machinery", "utilities", "safety", "effluent",
           "quality", "monitoring", "cross-system"]


def overall(latest: list[dict], health: dict | None = None) -> tuple[str, str]:
    """(colour, words) for the pill at the top of every page."""
    n = sum(r["status"] == "pending" for r in latest)
    if n:
        return "red", f"{n} open alert{'s' if n != 1 else ''}"
    if (health or {}).get("status") == "stalled":
        return "amber", "No new data"
    return "green", "All systems normal"
