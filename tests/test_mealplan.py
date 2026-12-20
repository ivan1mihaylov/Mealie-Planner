"""Mealie's meal plan: servings multipliers, whole-week entries and the order
of entries in a day.

    python3 tests/test_mealplan.py
"""

from __future__ import annotations

import asyncio
from datetime import date
import types

import support
from support import check, done

from mealie_planner.mealie import MealieClient
from mealie_planner.service import PlannerService

salmon = {"id": "s", "slug": "syomga", "name": "Сьомга на фурна", "ingredients": [
    {"food": "сьомга", "quantity": 500, "unit": "г"}, {"food": "лимони", "quantity": 1, "unit": None}]}
beans = {"id": "b", "slug": "bob", "name": "Боб", "ingredients": [{"food": "боб", "quantity": 500, "unit": "г"}]}
soup = {"id": "p", "slug": "supa", "name": "Супа", "ingredients": [{"food": "картофи", "quantity": 400, "unit": "г"}]}


class FakeMealie:
    """The meal plan as Mealie 3.32 returns it."""

    url = "http://mealie:9000"

    def __init__(self, entries):
        self.entries = entries
        self.asked = []
        self.created = []
        self.deleted = []

    async def group(self):
        return "home"

    async def on_hand(self):
        return set()

    async def mealplans(self, start, end, *, week_entries=False):
        self.asked.append((start, end, week_entries))
        # Returned either way, as a Mealie that does not know the parameter might.
        return list(self.entries)

    async def add_mealplan(self, day, meal, recipe_id, scale=None):
        self.created.append((day, meal, recipe_id, scale))
        return {"id": 100 + len(self.created)}

    async def delete_mealplan(self, plan_id):
        self.deleted.append(plan_id)


def entry(entry_id, day, recipe_id, *, meal="dinner", scale=1.0, position=0, end=None):
    return {"id": entry_id, "date": day, "endDate": end, "entryType": meal, "recipeId": recipe_id,
            "recipeScale": scale, "position": position}


async def main():
    hass = types.SimpleNamespace(data={})
    service = PlannerService(hass, types.SimpleNamespace(data={"mealie_url": "http://mealie:9000", "mealie_token": "t"}, options={}))
    service.recipes.recipes = {r["id"]: r for r in (salmon, beans, soup)}
    service._recipes_read = support._Dt.utcnow()
    week = date(2026, 10, 5)
    service.settings["slots"] = {str(day): ["dinner"] for day in range(7)}
    service.mealie = FakeMealie([
        # A whole-week entry belongs to no day.
        entry(4, "2026-10-05", "b", end="2026-10-11"),
        # Two dinners on Tuesday: the one arranged first counts, whatever the list order.
        entry(2, "2026-10-06", "b", position=1),
        entry(1, "2026-10-05", "s", scale=2.0),
        entry(3, "2026-10-06", "p", position=0),
    ])

    view = await service.async_week(week)
    planned = {s["key"]: (s["recipe"] or {}).get("id") for s in view["slots"] if s["recipe"]}
    check("the entry arranged first in a day counts", planned.get("2026-10-06|dinner"), "p")
    check("week entries take no day's slot", planned.get("2026-10-05|dinner"), "s")
    check("the week's own entries are read without week entries", service.mealie.asked[0][2], False)
    scales = {s["key"]: s["scale"] for s in view["slots"] if s["recipe"]}
    check("the multiplier is shown", (scales["2026-10-05|dinner"], scales["2026-10-06|dinner"]), (2.0, None))

    basket = {i["name"]: i for i in view["basket"]}
    check("products follow the multiplier", (basket["сьомга"]["quantity"], basket["лимони"]["quantity"]), (1000.0, 2.0))
    check("other meals as written", basket["картофи"]["quantity"], 400.0)

    # Changing the recipe of a doubled meal keeps it doubled, also in Mealie.
    view = await service.async_update_slot(week, "2026-10-05|dinner", set_recipe=True, recipe_id="b", locked=None)
    basket = {i["name"]: i for i in view["basket"]}
    check("new recipe, same multiplier", basket["боб"]["quantity"], 1000.0)
    await service.async_save(week)
    check("old entry replaced", service.mealie.deleted, [1])
    check("written with the multiplier", service.mealie.created, [("2026-10-05", "dinner", "b", 2.0)])

    # A cleared meal forgets its multiplier.
    service.mealie.entries = [entry(101, "2026-10-05", "b", scale=2.0), entry(3, "2026-10-06", "p")]
    await service.async_week(week)
    await service.async_update_slot(week, "2026-10-05|dinner", set_recipe=True, recipe_id=None, locked=None)
    await service.async_save(week)
    service.mealie.entries = [entry(3, "2026-10-06", "p")]
    view = await service.async_update_slot(week, "2026-10-05|dinner", set_recipe=True, recipe_id="s", locked=None)
    check("cleared and refilled: as written", {i["name"]: i for i in view["basket"]}["сьомга"]["quantity"], 500.0)

    # Recipes planned for a whole week count as cooked lately.
    service.mealie.entries = [entry(9, "2026-09-28", "s", end="2026-10-04")]
    service.mealie.asked.clear()
    recent = await service._recent(week)
    check("lately cooked includes week entries", (recent, service.mealie.asked[-1][2]), ({"s"}, True))


async def client():
    """What goes over the wire."""
    sent = []
    mealie = MealieClient(None, "http://mealie:9000/", "t")

    async def request(method, path, *, params=None, json=None, timeout=30):
        sent.append((method, path, params, json))
        return {"items": [], "total_pages": 1} if method == "GET" else {"id": 1}

    mealie._request = request
    await mealie.mealplans("2026-10-05", "2026-10-11")
    await mealie.mealplans("2026-09-21", "2026-10-04", week_entries=True)
    check("no week entries unless asked", "include_week_entries" in sent[0][2], False)
    check("asked for", sent[1][2]["include_week_entries"], "true")
    await mealie.add_mealplan("2026-10-05", "dinner", "s")
    await mealie.add_mealplan("2026-10-05", "dinner", "s", 2.0)
    check("no multiplier for older Mealie", "recipeScale" in sent[2][3], False)
    check("multiplier sent", sent[3][3]["recipeScale"], 2.0)


asyncio.run(main())
asyncio.run(client())
done()
