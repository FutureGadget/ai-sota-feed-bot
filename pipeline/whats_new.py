"""Which models and skills are new: the "New" labels on /models and /skills, and the home page's line.

One rule, read by every page, so the count on the home page is the number of
labels behind its link:

- a model is new for ``new.model_days`` days from its release date. A model no
  source dates yet counts from the day OpenRouter listed it, and its label says
  "Listed". (On 2026-12-26, 65 of the 70 models with both dates were listed
  no later than four days after their release.)
- a skill setup is new for ``new.skill_days`` days from the creation of its
  oldest repository, and only the Rising list labels it. The day Skill Radar
  first saw a repository says nothing about its age and is never used.

No clock is read. "Today" is the newest check time in the committed data, so an
unchanged repository writes the same pages, and a label still expires while one
of the two collectors is down. Spec: docs/product-specs/whats-new.md.
"""

from __future__ import annotations

import html
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import locales  # noqa: E402
import render_home  # noqa: E402

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "home_sections.yaml"


def load_windows(path: Path = CONFIG_PATH) -> dict[str, int]:
    import yaml

    cfg = (yaml.safe_load(path.read_text(encoding="utf-8")) or {})["new"]
    return {key: int(cfg[key]) for key in ("model_days", "skill_days")}


def _day(value: object) -> date | None:
    """The UTC day of an ISO date or time, None for anything else."""
    try:
        found = datetime.fromisoformat(str(value).strip())
    except ValueError:
        return None
    return (found.astimezone(timezone.utc) if found.tzinfo else found).date()


def data_day(models: dict, skills: dict | None = None) -> date | None:
    """The day of the newest check in the data."""
    catalog = ((models.get("sources") or {}).get("openrouter") or {}).get("catalog_checked_at")
    stamps = (models.get("generated_at"), catalog, (skills or {}).get("generated_at"))
    return max(filter(None, map(_day, stamps)), default=None)


def mark_models(artifact: dict, days: int) -> None:
    """Stamp ``new`` (``{"basis": "released" | "listed", "date"}``) on the primary row of each new model."""
    today = data_day(artifact)
    groups: dict[str, list[dict]] = {}
    for row in artifact.get("models") or []:
        row.pop("new", None)
        groups.setdefault(row.get("url_slug"), []).append(row)
    for group in groups.values():
        for basis, field in (("released", "release_date"), ("listed", "catalog_added_at")):
            # The oldest date: a new effort level does not make a model new.
            first = min(filter(None, (_day(row.get(field)) for row in group)), default=None)
            if first is None:
                continue
            if today and 0 <= (today - first).days < days:
                primary = next((row for row in group if row.get("primary")), group[0])
                primary["new"] = {"basis": basis, "date": first.isoformat()}
            break


def mark_skills(artifact: dict, today: date | None, days: int) -> None:
    """Stamp ``new`` (``{"date"}``, the day the repository was created) on each new setup of the Rising list."""
    built = _day(artifact.get("generated_at"))
    for entry in (artifact.get("lanes") or {}).get("rising") or []:
        entry.pop("new", None)
        age = entry.get("age_days")
        if today and built and isinstance(age, int):
            created = built - timedelta(days=age)
            if (today - created).days < days:
                entry["new"] = {"date": created.isoformat()}


def counts(models: dict, skills: dict) -> dict[str, int]:
    rising = (skills.get("lanes") or {}).get("rising") or []
    return {
        "models": sum(1 for row in models.get("models") or [] if row.get("new")),
        "skills": sum(1 for entry in rising if entry.get("new")),
    }


# (what is counted, the page that labels them, the text of one, the text of many)
LINKS = (
    ("models", "/models?new=1#list", "whatsNew.modelsOne", "whatsNew.modelsMany"),
    ("skills", "/skills#rising", "whatsNew.skillsOne", "whatsNew.skillsMany"),
)


def seed_block(found: dict[str, int], code: str) -> str:
    """The home page's line, markers included; an empty region when nothing is new."""
    ui = locales.ui(code)
    links = [
        f'<a href="{href}" data-track="whats-new">'
        + html.escape(ui[one if found[name] == 1 else many].replace("{n}", str(found[name])), quote=False)
        + "</a>"
        for name, href, one, many in LINKS
        if found.get(name)
    ]
    if not links:
        return render_home.seed("whats-new", "")
    label = html.escape(ui["whatsNew.label"], quote=False)
    return render_home.seed("whats-new", f'<p class="whats-new"><b>{label}</b> {" · ".join(links)}</p>')
