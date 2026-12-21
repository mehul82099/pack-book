# pack-book

What your packaging costs in billed weight: the void ratio of every shipment you send, the volumetric weight the box size creates, and the kilos you paid for that were air.

One JSON file, one Python file, no dependencies, no network, and no clock reads.

## The problem

Razorpay's Fix My Itch list carries this one in **E-commerce**: "Why do small online orders arrive in oversized wasteful packaging?", itch score 76.5. Checked on the live list on **2026-12-21** (`razorpay.com/m/fix-my-itch`, ALL PROBLEMS, E-commerce filter).

The list is curated by Razorpay from what people submitted. The score is theirs, not a demand survey, and this repo does not claim the problem is big or that anyone asked for this tool.

The customer sees a wasteful box. The seller pays for it twice: once for the box and filler, and again because couriers bill on the larger of actual weight and volumetric weight. This tool works the seller's side of that: record your products, your boxes and what you shipped in what, and see the kilos you were charged for that were air.

## How the weight is worked out

Couriers bill on the greater of the actual weight and the volumetric weight of the box:

```
volumetric weight (kg) = length x width x height (cm) / 5000
billed weight          = max(actual weight, volumetric weight)
```

The divisor is the carrier's, not this tool's. Delhivery's own help page divides surface and express volume by 5000 ([help.delhivery.com](https://help.delhivery.com/docs/calculating-volumetric-weight)), and Shiprocket lists 5000 as its default, 6000 for Aramex and 4500 for FedEx surface ([support.shiprocket.in](https://support.shiprocket.in/support/solutions/articles/43000664204-how-to-calculate-the-volumetric-weight-of-my-shipment-)). This tool uses **5000** and says so; it is one constant at the top of the file if your carrier differs.

## What it does

| Command | What it records |
| --- | --- |
| `product NAME --l CM --w CM --h CM --g G` | a product and the size of its packed form |
| `box NAME --l CM --w CM --h CM --g G` | a box you keep in stock, with its empty weight |
| `ship PRODUCT... --box BOX --on DATE [--extra G]` | a shipment, with optional packing material in grams |
| `suggest PRODUCT...` | the smallest of your boxes that fits, with void ratio and billed weight |
| `report --from DATE --to DATE` | every shipment in the range, with totals for air and void |

Nothing else: no courier API, no label printing, no stock, no rates.

## Quick start

Run in a folder of its own; the book is `pack-book.json` there.

```
$ python3 pack_book.py product "Ceramic mug" --l 12 --w 10 --h 11 --g 380
added p1 Ceramic mug (12x10x11 cm, 380 g, 1320 cm3)
$ python3 pack_book.py product "Cable 1 m" --l 12 --w 8 --h 3 --g 60
added p2 Cable 1 m (12x8x3 cm, 60 g, 288 cm3)
$ python3 pack_book.py product "Candle jar" --l 9 --w 9 --h 12 --g 420
added p3 Candle jar (9x9x12 cm, 420 g, 972 cm3)
$ python3 pack_book.py box "Small" --l 15 --w 12 --h 12 --g 60
added b1 Small (15x12x12 cm, empty 60 g, 2160 cm3, dim weight 0.432 kg)
$ python3 pack_book.py box "Medium" --l 25 --w 20 --h 15 --g 120
added b2 Medium (25x20x15 cm, empty 120 g, 7500 cm3, dim weight 1.500 kg)
$ python3 pack_book.py box "Large" --l 40 --w 30 --h 25 --g 200
added b3 Large (40x30x25 cm, empty 200 g, 30000 cm3, dim weight 6.000 kg)
$ python3 pack_book.py ship p1 --box b1 --on 2026-12-05
shipped s1 on 2026-12-05 in b1: 1 product, 39% void, billed 0.440 kg
$ python3 pack_book.py ship p1 --box b2 --on 2026-12-08
shipped s2 on 2026-12-08 in b2: 1 product, 82% void, billed 1.500 kg
$ python3 pack_book.py ship p1 p2 --box b1 --on 2026-12-11
shipped s3 on 2026-12-11 in b1: 2 products, 26% void, billed 0.500 kg
$ python3 pack_book.py ship p3 --box b2 --on 2026-12-15
shipped s4 on 2026-12-15 in b2: 1 product, 87% void, billed 1.500 kg
$ python3 pack_book.py ship p3 --box b3 --on 2026-12-18
shipped s5 on 2026-12-18 in b3: 1 product, 97% void, billed 6.000 kg
$ python3 pack_book.py suggest p1
for p1 Ceramic mug
  b1 Small (15x12x12 cm): 39% void, billed 0.440 kg
  b2 Medium (25x20x15 cm): 82% void, billed 1.500 kg OVERSIZED DIM CHARGED
  b3 Large (40x30x25 cm): 96% void, billed 6.000 kg OVERSIZED DIM CHARGED
$ python3 pack_book.py report --from 2026-12-01 --to 2026-12-31
report 2026-12-01 to 2026-12-31
  s1 2026-12-05 Ceramic mug in Small: 39% void, actual 0.440 kg, dim 0.432 kg, billed 0.440 kg, air 0.000 kg
  s2 2026-12-08 Ceramic mug in Medium: 82% void, actual 0.500 kg, dim 1.500 kg, billed 1.500 kg, air 1.000 kg  OVERSIZED DIM CHARGED
  s3 2026-12-11 Ceramic mug +1 in Small: 26% void, actual 0.500 kg, dim 0.432 kg, billed 0.500 kg, air 0.000 kg
  s4 2026-12-15 Candle jar in Medium: 87% void, actual 0.540 kg, dim 1.500 kg, billed 1.500 kg, air 0.960 kg  OVERSIZED DIM CHARGED
  s5 2026-12-18 Candle jar in Large: 97% void, actual 0.620 kg, dim 6.000 kg, billed 6.000 kg, air 5.380 kg  OVERSIZED DIM CHARGED
5 shipments, 3 oversized, 0 tight, 3 dim charged, 2.600 kg actual, 9.940 kg billed, 7.340 kg paid for air, average void 66%
```

## What the numbers mean

- **Void ratio**: how much of the box volume was not product. `(box volume - product volume) / box volume`. The product volume is the sum of the packed sizes you entered, so a shape that leaves gaps inside its own footprint is not counted.
- **OVERSIZED** at 60% void or more, **TIGHT** at 10% or less, **DIM CHARGED** when the volumetric weight beats the actual weight by more than 0.05 kg.
- **Air**: billed weight minus actual weight, in kilos. That is what you paid for and did not ship.
- **Fits**: a product fits a box if its three sides fit the box's three sides in some rotation. No diagonal packing, no soft-box squeezing, no filler taken into account.
- **Totals**: actual, billed and air kilos across the range, plus the average void ratio.

Every report takes `--from` and `--to`, so the same book gives the same numbers later. The tool never reads the clock; a missing date is an error, not today.

## Limits

- It records what you type. Sizes are your measurements of the packed product, not the bare product, and a wrong measurement gives a wrong answer.
- One divisor, 5000. If your carrier uses 4000, 4500 or 6000, the volumetric kilos here will not match your invoice; change the constant and re-run.
- Couriers usually round up to the next full kilogram. This tool reports the exact weight, so the bill will be at or above the billed figure shown, never below.
- The box is assumed to be filled with the product sizes you entered. Packing material is counted in the weight (`--extra`) but not in the volume.
- One JSON file, one person at a time. No locking, no encryption, no history, no undo beyond your own copy.
- Durability is limited to what is tested here: a write goes to a temporary file in the same folder and is then swapped in, so a failed write leaves the old book intact. There is no backup.
- Dates are `YYYY-MM-DD` only, with no timezone handling. Centimetres and grams only; no inches.
- Python 3.9 or newer. No third-party packages.

## Landscape, checked 2026-12-21

None of these were installed, tested or compared in detail; they are what a search for this problem turns up, so that nobody mistakes this repo for the only option.

- **Cartonization software** for warehouses and e-commerce: PackOpti, Optioryx, PackToolbox, Box On Demand, Fillful, Perseuss. These pick or cut the right box from an order and plug into a warehouse system.
- **Courier volumetric-weight calculators** from Delhivery, Shiprocket and UPS, which turn one box's dimensions into a billed weight.
- **Carrier help pages** that state the divisor, which is where the 5000 above comes from.

This repo is much smaller than any of them on purpose: one file, no dependencies, no account, no integration. It audits what you already shipped and tells you which shipments were air.

## Tests

```
python -m unittest -v
```

25 tests, standard library only. They cover product and box records, the fit rule including rotation, a product that does not fit, shipping with extra packing weight, the suggestion order, void and billed-weight arithmetic, flags at the thresholds, range filtering and reversed ranges, and a failed atomic replace leaving the old book intact with no temporary file behind.

CI runs the same suite on ubuntu-24.04 and windows-latest with Python 3.9 and 3.13.

## License

MIT. Copyright (c) 2026 Mehul Jhabak.
