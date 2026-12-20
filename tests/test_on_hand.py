"""Foods marked as at home in Mealie: kept apart in the week's products.

    python3 tests/test_on_hand.py
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
import types

import support
from support import check, done

from mealie_planner import shopping
from mealie_planner.mealie import MealieClient, PlannerError
from mealie_planner.service import ON_HAND_EVERY, PlannerService

stew = {"id": "s", "slug": "yahniya", "name": "Яхния", "ingredients": [
    {"food": "Сол", "quantity": 1, "unit": "ч.л."},
    {"food": "олио", "quantity": 2, "unit": "с.л."},
    {"food": "картофи", "quantity": 600, "unit": "г"},
    {"food": None, "text": "черен пипер", "quantity": None, "unit": None}]}

FOODS = [
    # Mealie lists the households that have each food at home, by slug.
    {"id": "f1", "name": "сол", "householdsWithIngredientFood": ["family"]},
    {"id": "f2", "name": "Олио", "householdsWithIngredientFood": ["family", "neighbours"]},
    {"id": "f3", "name": "картофи", "householdsWithIngredientFood": ["neighbours"]},
    {"id": "f4", "name": "черен пипер", "householdsWithIngredientFood": ["family"]},
    {"id": "f5", "name": "брашно"},
]


async def client():
    """Which foods count as at home: this household's, not another's."""
    sent = []
    mealie = MealieClient(None, "http://mealie:9000/", "t")

    async def request(method, path, *, params=None, json=None, timeout=30):
        sent.append(path)
        if path == "/api/users/self":
            return {"groupSlug": "home", "householdSlug": "family", "householdId": "h-1"}
        if path == "/api/foods":
            return {"items": FOODS, "total_pages": 1}
        raise AssertionError(path)

    mealie._request = request
    names = await mealie.on_hand()
    check("this household's foods at home", names, {"сол", "Олио", "черен пипер"})
    check("...another household's do not count", "картофи" in names, False)
    check("...the household is learnt from the token's user", sent[:2], ["/api/users/self", "/api/foods"])
    await mealie.on_hand()
    check("...once", sent.count("/api/users/self"), 1)

    # Some Mealie versions list households by id.
    async def by_id(method, path, *, params=None, json=None, timeout=30):
        if path == "/api/foods":
            return {"items": [{"name": "мед", "householdsWithIngredientFood": ["h-1"]}], "total_pages": 1}
        return await request(method, path)

    mealie._request = by_id
    check("a household named by id counts too", await mealie.on_hand(), {"мед"})


async def products():
    """The week's products: what is at home comes apart, last."""
    items = shopping.aggregate([stew])
    shopping.mark_on_hand(items, {"сол", "олио", "черен пипер"})
    marked = {item["name"]: item["on_hand"] for item in items}
    check("a food at home is marked, whatever the case", marked["Сол"], True)
    check("...one that is not, is not", marked["картофи"], False)
    check("a line with no food matches by its text", marked["черен пипер"], True)


async def service_view():
    hass = types.SimpleNamespace(data={})
    service = PlannerService(hass, types.SimpleNamespace(data={"mealie_url": "http://mealie:9000", "mealie_token": "t"}, options={}))
    service.recipes.recipes = {"s": stew}
    service._recipes_read = support._Dt.utcnow()
    week = date(2026, 10, 5)
    service.settings["slots"] = {str(day): ["dinner"] for day in range(7)}

    class FakeMealie:
        url = "http://mealie:9000"

        def __init__(self):
            self.asked = 0
            self.fail = False

        async def group(self):
            return "home"

        async def mealplans(self, start, end, *, week_entries=False):
            return [{"id": 1, "date": "2026-10-05", "entryType": "dinner", "recipeId": "s"}] if not week_entries else []

        async def on_hand(self):
            self.asked += 1
            if self.fail:
                raise PlannerError("Mealie не отговаря.", "cannot_connect")
            return {"сол", "Олио"}

    service.mealie = FakeMealie()
    view = await service.async_week(week)
    basket = {item["name"]: item for item in view["basket"]}
    check("the week's view marks what is at home", (basket["Сол"]["on_hand"], basket["олио"]["on_hand"], basket["картофи"]["on_hand"]), (True, True, False))
    check("...still listing it, as a recipe may need more than is left", len(basket), 4)

    await service.async_week(week)
    check("Mealie is not asked again right away", service.mealie.asked, 1)

    clock = support._Dt.utcnow
    later = clock() + ON_HAND_EVERY + timedelta(seconds=1)
    support._Dt.utcnow = classmethod(lambda cls: later)
    service.mealie.fail = True
    view = await service.async_week(week)
    basket = {item["name"]: item for item in view["basket"]}
    check("...but after a while it is", service.mealie.asked, 2)
    check("a Mealie that does not answer keeps the last answer", basket["Сол"]["on_hand"], True)
    check("...and says why", service.on_hand_error, "Mealie не отговаря.")
    support._Dt.utcnow = clock

    # Diagnostics say how the foods at home were read, and give no secret away.
    from mealie_planner import diagnostics

    entry = types.SimpleNamespace(
        data={"mealie_url": "http://mealie:9000", "mealie_token": "secret-token", "ai_api_key": "sk-secret"},
        options={"planner_mode": "local"},
        runtime_data=service,
    )
    report = await diagnostics.async_get_config_entry_diagnostics(hass, entry)
    check("diagnostics count the recipes", report["recipes"], 1)
    check("...show the foods at home were last not read, and why", (report["on_hand"]["foods"], report["on_hand"]["error"]), (2, "Mealie не отговаря."))
    check("...and give away neither the token nor the AI key", ("secret-token" in repr(report), "sk-secret" in repr(report)), (False, False))
    check("...while saying which settings are set", report["entry"]["data"]["mealie_token"], "**REDACTED**")


asyncio.run(client())
asyncio.run(products())
asyncio.run(service_view())
done()
