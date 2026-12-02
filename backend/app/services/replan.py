"""Port of replan.mjs — weekly capacity simulation."""


def monday(iso: str) -> str:
    from datetime import datetime, timedelta, timezone

    d = datetime.strptime(iso[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    days_back = (d.weekday() + 7) % 7
    d = d - timedelta(days=days_back)
    return d.date().isoformat()


def following(iso: str) -> str:
    from datetime import date, timedelta

    d = date.fromisoformat(iso[:10]) + timedelta(days=7)
    return d.isoformat()


def simulate(entries, cases, resources, entry_id: str, start: str) -> dict:
    item = next((e for e in entries if e["id"] == entry_id and e.get("kind") == "Planned"), None)
    week = monday(start)
    if not item or not item.get("caseId"):
        raise ValueError("Choose an allocation linked to a use case.")
    if week >= item["week"]:
        raise ValueError("Choose a week earlier than the current allocation.")
    person = next((r for r in resources if r["id"] == item["resource"]), None)
    if not person or not person.get("capacity") or item["days"] > person["capacity"]:
        raise ValueError("Split the allocation into blocks within weekly capacity first.")
    work = [{**e} for e in entries if e.get("resource") == item["resource"] and e.get("kind") == "Planned"]
    moves: list[dict] = []

    def move(e, to):
        old = next((m for m in moves if m["id"] == e["id"]), None)
        if old:
            old["to"] = to
        else:
            moves.append({"id": e["id"], "caseId": e.get("caseId"), "days": e["days"], "from": e["week"], "to": to})
        e["week"] = to

    move(next(w for w in work if w["id"] == entry_id), week)
    cursor = week
    for n in range(520):
        current = [e for e in work if e["week"] == cursor]
        load = sum(e["days"] for e in current)
        if load <= person["capacity"]:
            if cursor >= item["week"] and cursor >= max(m["to"] for m in moves):
                break
        else:
            def rank(e):
                c = next((x for x in cases if x["id"] == e.get("caseId")), {})
                pr = c.get("rank")
                if pr is not None:
                    return pr
                return {"High": 1, "Medium": 2, "Low": 3}.get(c.get("priority"), 4)

            candidates = sorted(
                [e for e in current if e["id"] != entry_id],
                key=rank,
                reverse=True,
            )
            for e in candidates:
                if load <= person["capacity"]:
                    break
                if e["days"] > person["capacity"]:
                    raise ValueError("A displaced allocation exceeds weekly capacity.")
                load -= e["days"]
                move(e, following(cursor))
        cursor = following(cursor)
        if n == 519:
            raise ValueError("Scenario exceeds the planning horizon.")
    return {"person": person["name"], "capacity": person["capacity"], "moves": moves}