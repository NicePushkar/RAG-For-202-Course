"""Regenerate the demo distribution from the supplied synthetic source files."""

import csv
import hashlib
import io
import json
from pathlib import Path
from collections import Counter

source = Path("data")
out = Path("runtime/generated/data")


def write(name, data):
    target = out / name
    target.parent.mkdir(exist_ok=True, parents=True)
    target.write_bytes(data)


def roster(names):
    departments = ["HR", "Finance", "IT", "Operations", "Legal"]
    seats = [
        (d, r)
        for d in departments
        for r in ("Employee", "Employee", "Manager", "Department Admin")
    ]
    seats.extend((d, "Reviewer") for d in ("HR", "Legal", "Operations"))
    seats.extend((d, "Auditor") for d in ("Finance", "Legal", "IT"))
    seats.append(("Operations", "Employee"))
    names = iter(names)
    for tenant, code in [("Retail", "nwr"), ("Logistics", "nwl")]:
        for i, (department, role) in enumerate(seats, 1):
            name = next(names)
            email = (
                name.lower().replace(" ", ".")
                + "@"
                + tenant.lower()
                + ".northwind.example"
            )
            yield dict(
                user_id=f"{code}-u{i:03}",
                name=name,
                email=email,
                company="Northwind " + tenant,
                department=department,
                role=role,
                active=str(i != 27).lower(),
            )


def generate():
    # The source records and authored document bodies remain the source of truth.
    datasets = {}
    for f in sorted((source / "datasets").iterdir()):
        records = (
            json.loads(f.read_text(encoding="utf8"))
            if f.suffix == ".json"
            else list(csv.DictReader(f.open(encoding="utf-8-sig")))
        )
        if f.stem == "users":
            rebuilt = list(roster(r["name"] for r in records))
            assert rebuilt == records, "Generated role matrix differs from seed"
            records = rebuilt
        datasets[f.stem] = records
        if f.suffix == ".csv":
            buf = io.StringIO(newline="")
            writer = csv.DictWriter(
                buf, fieldnames=list(records[0]), lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(records)
            content = buf.getvalue()
        else:
            content = json.dumps(records, ensure_ascii=False, indent=2) + "\n"
        write(f.relative_to(source), content.encode("utf8"))
    users = {r["user_id"]: r for r in datasets["users"]}
    docs = datasets["documents"]
    versions = docs + [
        x["new_document"]
        for x in datasets["lifecycle_scenarios"]
        if "new_document" in x
    ]
    hashes = {}
    for m in versions:
        path = Path(m["file_path"]).relative_to("data")
        body = (source / path).read_bytes()
        assert path.suffix[1:] == m["format"]
        write(path, body)
        hashes[path.as_posix()] = hashlib.sha256(body).hexdigest()
    assert all(
        x["user_id"] in users
        for x in datasets["evaluation_set"] + datasets["security_tests"]
    )
    for company in {r["company"] for r in users.values()}:
        roles = Counter(
            r["role"]
            for r in users.values()
            if r["active"] == "true" and r["company"] == company
        )
        current = [
            m for m in docs if m["company"] == company and not m["superseded_on"]
        ]
        assert len(roles) == 5 and min(roles.values()) >= 3 and len(current) >= 40
        levels = Counter(m["access_level"] for m in current)
        assert levels["Department"] >= 10 and levels["Managers only"] >= 5
        print(company, len(current), dict(levels))
    write("manifest.json", json.dumps(hashes, indent=2, sort_keys=True).encode())
    # A predictable independent upload for use in the demo without altering the KB.
    for v, days in enumerate((12, 18), 1):
        write(
            f"demo/courier-v{v}.md",
            f"# Courier process\n## 1. Claims\nSubmit a blue parcel claim within {days} working days.".encode(),
        )
    print(len(hashes), "document files verified")


if __name__ == "__main__":
    generate()
