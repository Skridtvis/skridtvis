"""A supplier plug for the tests only: invented answers, no network."""


def check(lines, options):
    if options.get("down"):
        raise ConnectionError("test supplier is down")
    out = []
    for l in lines:
        if l["part"] == "3001":
            out.append({"verdict": "sure", "qty_sure": 5, "as_of": "2000-01-01T00:00:00Z", "reason": ""})
        else:
            out.append({"verdict": "limited", "qty_sure": 1, "as_of": "2000-01-01T00:00:00Z", "reason": "few on hand"})
    return out
