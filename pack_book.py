#!/usr/bin/env python3
"""pack-book - what your packaging really costs in billed weight.

Every shipment you record gets a void ratio (how much of the box was air),
a volumetric weight from the box size, and the billed weight the courier
will charge on. No dependencies, no network, no clock reads.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import date

DEFAULT_DATA = "pack-book.json"
DIM_DIVISOR = 5000.0  # cm3 per kg, the usual Indian courier divisor
OVERSIZED_PCT = 60.0
TIGHT_PCT = 10.0
DIM_CHARGE_KG = 0.05


class UserError(Exception):
    """Something the person running the tool can fix."""


def empty_book():
    return {
        "version": 1,
        "products": {},
        "boxes": {},
        "shipments": {},
        "counters": {"product": 0, "box": 0, "shipment": 0},
    }


def load(path):
    if not os.path.exists(path):
        return empty_book()
    with open(path, "r", encoding="utf-8") as handle:
        raw = handle.read()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise UserError("error: %s is not valid JSON (%s)" % (path, exc.msg))
    if not isinstance(data, dict) or data.get("version") != 1:
        raise UserError("error: %s is not a pack-book file (version 1 expected)" % path)
    for key in ("products", "boxes", "shipments"):
        if not isinstance(data.get(key), dict):
            raise UserError("error: %s has no %r section" % (path, key))
    counters = data.get("counters")
    if not isinstance(counters, dict):
        counters = {}
        data["counters"] = counters
    for key in ("product", "box", "shipment"):
        if not isinstance(counters.get(key), int):
            counters[key] = 0
    return data


def save(path, data):
    directory = os.path.dirname(os.path.abspath(path)) or "."
    handle_fd, tmp = tempfile.mkstemp(prefix=".pack-book-", dir=directory)
    try:
        with os.fdopen(handle_fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_date(text, what):
    if not DATE_RE.match(text or ""):
        raise UserError("error: %s needs a date as YYYY-MM-DD, got %r" % (what, text))
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise UserError("error: %s is not a real date: %r" % (what, text))


def parse_cm(text, what):
    if text is None or not re.match(r"^\d+(\.\d{1,2})?$", text):
        raise UserError("error: %s needs centimetres like 30 or 30.5, got %r" % (what, text))
    value = float(text)
    if value <= 0:
        raise UserError("error: %s must be more than zero, got %r" % (what, text))
    return value


def parse_g(text, what):
    if text is None or not re.match(r"^\d+(\.\d{1,2})?$", text):
        raise UserError("error: %s needs grams like 450 or 450.5, got %r" % (what, text))
    value = float(text)
    if value <= 0:
        raise UserError("error: %s must be more than zero, got %r" % (what, text))
    return value


def volume(l, w, h):
    return float(l) * float(w) * float(h)


def dims_text(item):
    return "%gx%gx%g cm" % (item["l"], item["w"], item["h"])


def fits(product, box):
    product_sides = sorted([product["l"], product["w"], product["h"]])
    box_sides = sorted([box["l"], box["w"], box["h"]])
    return all(side <= limit for side, limit in zip(product_sides, box_sides))


def kg(grams):
    return "%.3f kg" % (grams / 1000.0)


def plural(count, word, many=None):
    return "%d %s" % (count, word if count == 1 else (many or word + "s"))


def require(data, section, item_id, label):
    item = data[section].get(item_id)
    if item is None:
        raise UserError("error: no %s %r in this book" % (label, item_id))
    return item


def cmd_product(data, args):
    name = (args.name or "").strip()
    if not name:
        raise UserError("error: a product needs a name")
    l = parse_cm(args.l, "--l")
    w = parse_cm(args.w, "--w")
    h = parse_cm(args.h, "--h")
    g = parse_g(args.g, "--g")
    data["counters"]["product"] += 1
    product_id = "p%d" % data["counters"]["product"]
    data["products"][product_id] = {"name": name, "l": l, "w": w, "h": h, "g": g}
    return [
        "added %s %s (%s, %d g, %d cm3)"
        % (product_id, name, dims_text(data["products"][product_id]), round(g), round(volume(l, w, h)))
    ]


def cmd_box(data, args):
    name = (args.name or "").strip()
    if not name:
        raise UserError("error: a box needs a name")
    l = parse_cm(args.l, "--l")
    w = parse_cm(args.w, "--w")
    h = parse_cm(args.h, "--h")
    g = parse_g(args.g, "--g")
    data["counters"]["box"] += 1
    box_id = "b%d" % data["counters"]["box"]
    data["boxes"][box_id] = {"name": name, "l": l, "w": w, "h": h, "g": g}
    box = data["boxes"][box_id]
    return [
        "added %s %s (%s, empty %d g, %d cm3, dim weight %.3f kg)"
        % (box_id, name, dims_text(box), round(g), round(volume(l, w, h)), volume(l, w, h) / DIM_DIVISOR)
    ]


def shipment_numbers(data, shipment):
    box = data["boxes"][shipment["box"]]
    products = [data["products"][pid] for pid in shipment["products"]]
    item_volume = sum(volume(p["l"], p["w"], p["h"]) for p in products)
    box_volume = volume(box["l"], box["w"], box["h"])
    void_pct = 100.0 * (box_volume - item_volume) / box_volume
    actual_g = sum(p["g"] for p in products) + box["g"] + shipment["extra_g"]
    actual_kg = actual_g / 1000.0
    volumetric_kg = box_volume / DIM_DIVISOR
    billed_kg = max(actual_kg, volumetric_kg)
    return {
        "item_volume": item_volume,
        "box_volume": box_volume,
        "void_pct": void_pct,
        "actual_kg": actual_kg,
        "volumetric_kg": volumetric_kg,
        "billed_kg": billed_kg,
        "air_kg": max(0.0, billed_kg - actual_kg),
    }


def flags_for(numbers):
    flags = []
    if numbers["void_pct"] >= OVERSIZED_PCT:
        flags.append("OVERSIZED")
    elif numbers["void_pct"] <= TIGHT_PCT:
        flags.append("TIGHT")
    if numbers["air_kg"] > DIM_CHARGE_KG:
        flags.append("DIM CHARGED")
    return flags


def cmd_ship(data, args):
    if not args.products:
        raise UserError("error: name at least one product to ship")
    if not data["boxes"]:
        raise UserError("error: no boxes in this book yet, add one with 'box add'")
    box = require(data, "boxes", args.box, "box")
    products = []
    for product_id in args.products:
        products.append((product_id, require(data, "products", product_id, "product")))
    for product_id, product in products:
        if not fits(product, box):
            raise UserError(
                "error: product %s (%s) does not fit box %s (%s)"
                % (product_id, dims_text(product), args.box, dims_text(box))
            )
    on = parse_date(args.on, "--on")
    extra_g = parse_g(args.extra, "--extra") if args.extra is not None else 0.0
    data["counters"]["shipment"] += 1
    shipment_id = "s%d" % data["counters"]["shipment"]
    data["shipments"][shipment_id] = {
        "products": [product_id for product_id, _ in products],
        "box": args.box,
        "on": on.isoformat(),
        "extra_g": extra_g,
    }
    numbers = shipment_numbers(data, data["shipments"][shipment_id])
    return [
        "shipped %s on %s in %s: %s, %s, billed %s"
        % (
            shipment_id,
            on.isoformat(),
            args.box,
            plural(len(products), "product"),
            "%.0f%% void" % numbers["void_pct"],
            kg(numbers["billed_kg"] * 1000),
        )
    ]


def cmd_suggest(data, args):
    if not args.products:
        raise UserError("error: name at least one product to fit")
    products = [require(data, "products", pid, "product") for pid in args.products]
    if not data["boxes"]:
        raise UserError("error: no boxes in this book yet, add one with 'box add'")
    options = []
    for box_id, box in data["boxes"].items():
        if all(fits(product, box) for product in products):
            options.append((volume(box["l"], box["w"], box["h"]), box_id, box))
    if not options:
        raise UserError(
            "error: none of your boxes fits %s" % ", ".join(args.products)
        )
    options.sort(key=lambda row: (row[0], row[1]))
    lines = ["for %s" % ", ".join("%s %s" % (pid, data["products"][pid]["name"]) for pid in args.products)]
    for _, box_id, box in options[:3]:
        fake = {
            "products": list(args.products),
            "box": box_id,
            "extra_g": 0.0,
        }
        numbers = shipment_numbers(data, fake)
        lines.append(
            "  %s %s (%s): %s void, billed %s%s"
            % (
                box_id,
                box["name"],
                dims_text(box),
                "%.0f%%" % numbers["void_pct"],
                kg(numbers["billed_kg"] * 1000),
                (" " + " ".join(flags_for(numbers))) if flags_for(numbers) else "",
            )
        )
    return lines


def cmd_report(data, args):
    start = parse_date(args.start, "--from")
    end = parse_date(args.end, "--to")
    if end < start:
        raise UserError("error: --to %s is before --from %s" % (end.isoformat(), start.isoformat()))
    rows = []
    for shipment_id, shipment in data["shipments"].items():
        on = date.fromisoformat(shipment["on"])
        if start <= on <= end:
            rows.append((on, shipment_id, shipment))
    if not rows:
        return ["report %s to %s: no shipments in this range" % (start.isoformat(), end.isoformat())]
    rows.sort(key=lambda row: (row[0], row[1]))
    lines = ["report %s to %s" % (start.isoformat(), end.isoformat())]
    totals = {"actual": 0.0, "billed": 0.0, "air": 0.0, "void": 0.0, "oversized": 0, "tight": 0, "dim": 0}
    for on, shipment_id, shipment in rows:
        numbers = shipment_numbers(data, shipment)
        flags = flags_for(numbers)
        box = data["boxes"][shipment["box"]]
        first = data["products"][shipment["products"][0]]["name"]
        more = len(shipment["products"]) - 1
        label = first if more == 0 else "%s +%d" % (first, more)
        lines.append(
            "  %s %s %s in %s: %.0f%% void, actual %s, dim %s, billed %s, air %s%s"
            % (
                shipment_id,
                on.isoformat(),
                label,
                box["name"],
                numbers["void_pct"],
                kg(numbers["actual_kg"] * 1000),
                kg(numbers["volumetric_kg"] * 1000),
                kg(numbers["billed_kg"] * 1000),
                kg(numbers["air_kg"] * 1000),
                ("  " + " ".join(flags)) if flags else "",
            )
        )
        totals["actual"] += numbers["actual_kg"]
        totals["billed"] += numbers["billed_kg"]
        totals["air"] += numbers["air_kg"]
        totals["void"] += numbers["void_pct"]
        if "OVERSIZED" in flags:
            totals["oversized"] += 1
        if "TIGHT" in flags:
            totals["tight"] += 1
        if "DIM CHARGED" in flags:
            totals["dim"] += 1
    count = len(rows)
    lines.append(
        "%s, %s, %s, %s, %s actual, %s billed, %s paid for air, average void %.0f%%"
        % (
            plural(count, "shipment"),
            plural(totals["oversized"], "oversized", "oversized"),
            plural(totals["tight"], "tight", "tight"),
            plural(totals["dim"], "dim charged", "dim charged"),
            kg(totals["actual"] * 1000),
            kg(totals["billed"] * 1000),
            kg(totals["air"] * 1000),
            totals["void"] / count,
        )
    )
    return lines


def build_parser():
    parser = argparse.ArgumentParser(
        prog="pack-book",
        description="What your packaging costs in billed weight.",
    )
    parser.add_argument("--data", default=DEFAULT_DATA, help="path to the book (default %s)" % DEFAULT_DATA)
    sub = parser.add_subparsers(dest="command")

    product = sub.add_parser("product", help="record a product and its packed size")
    product.add_argument("name")
    product.add_argument("--l", required=True)
    product.add_argument("--w", required=True)
    product.add_argument("--h", required=True)
    product.add_argument("--g", required=True)
    product.set_defaults(func=cmd_product)

    box = sub.add_parser("box", help="record a box you keep in stock")
    box.add_argument("name")
    box.add_argument("--l", required=True)
    box.add_argument("--w", required=True)
    box.add_argument("--h", required=True)
    box.add_argument("--g", required=True)
    box.set_defaults(func=cmd_box)

    ship = sub.add_parser("ship", help="record a shipment: products, box, date")
    ship.add_argument("products", nargs="+")
    ship.add_argument("--box", required=True)
    ship.add_argument("--on", required=True)
    ship.add_argument("--extra", help="packing material in grams")
    ship.set_defaults(func=cmd_ship)

    suggest = sub.add_parser("suggest", help="smallest box that fits the products")
    suggest.add_argument("products", nargs="+")
    suggest.set_defaults(func=cmd_suggest)

    report = sub.add_parser("report", help="void ratio and billed weight per shipment")
    report.add_argument("--from", dest="start", required=True)
    report.add_argument("--to", dest="end", required=True)
    report.set_defaults(func=cmd_report)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help(sys.stderr)
        return 2
    try:
        data = load(args.data)
        lines = args.func(data, args)
        if args.command in ("product", "box", "ship"):
            save(args.data, data)
        for line in lines:
            print(line)
    except UserError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except OSError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
