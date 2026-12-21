import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import pack_book as pb


class BookCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "book.json")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = pb.main(["--data", self.path] + list(args))
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 2
        return code, out.getvalue(), err.getvalue()

    def seed(self):
        self.run_cli("product", "Ceramic mug", "--l", "12", "--w", "10", "--h", "11", "--g", "380")
        self.run_cli("product", "Cable 1 m", "--l", "12", "--w", "8", "--h", "3", "--g", "60")
        self.run_cli("box", "Small", "--l", "15", "--w", "12", "--h", "12", "--g", "60")
        self.run_cli("box", "Medium", "--l", "25", "--w", "20", "--h", "15", "--g", "120")


class TestProduct(BookCase):
    def test_product_line(self):
        code, out, err = self.run_cli("product", "Ceramic mug", "--l", "12", "--w", "10", "--h", "11", "--g", "380")
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(out, "added p1 Ceramic mug (12x10x11 cm, 380 g, 1320 cm3)\n")

    def test_product_rejects_zero_side(self):
        code, _, err = self.run_cli("product", "Flat", "--l", "0", "--w", "10", "--h", "11", "--g", "380")
        self.assertEqual(code, 2)
        self.assertIn("--l must be more than zero", err)

    def test_product_rejects_bad_number(self):
        code, _, err = self.run_cli("product", "Flat", "--l", "twelve", "--w", "10", "--h", "11", "--g", "380")
        self.assertEqual(code, 2)
        self.assertIn("needs centimetres", err)

    def test_product_ids_increase(self):
        self.seed()
        self.assertEqual(sorted(json.load(open(self.path))["products"]), ["p1", "p2"])


class TestBox(BookCase):
    def test_box_line_shows_dim_weight(self):
        code, out, _ = self.run_cli("box", "Small", "--l", "15", "--w", "12", "--h", "12", "--g", "60")
        self.assertEqual(code, 0)
        self.assertEqual(out, "added b1 Small (15x12x12 cm, empty 60 g, 2160 cm3, dim weight 0.432 kg)\n")

    def test_box_rejects_bad_weight(self):
        code, _, err = self.run_cli("box", "Small", "--l", "15", "--w", "12", "--h", "12", "--g", "-5")
        self.assertEqual(code, 2)
        self.assertIn("--g needs grams", err)


class TestShip(BookCase):
    def setUp(self):
        super().setUp()
        self.seed()

    def test_ship_line(self):
        code, out, _ = self.run_cli("ship", "p1", "--box", "b1", "--on", "2026-12-05")
        self.assertEqual(code, 0)
        self.assertEqual(out, "shipped s1 on 2026-12-05 in b1: 1 product, 39% void, billed 0.440 kg\n")

    def test_ship_unknown_box(self):
        code, _, err = self.run_cli("ship", "p1", "--box", "b9", "--on", "2026-12-05")
        self.assertEqual(code, 2)
        self.assertIn("no box 'b9'", err)

    def test_ship_unknown_product(self):
        code, _, err = self.run_cli("ship", "p9", "--box", "b1", "--on", "2026-12-05")
        self.assertEqual(code, 2)
        self.assertIn("no product 'p9'", err)

    def test_ship_product_must_fit(self):
        self.run_cli("product", "Long shelf", "--l", "30", "--w", "10", "--h", "5", "--g", "900")
        code, _, err = self.run_cli("ship", "p3", "--box", "b1", "--on", "2026-12-05")
        self.assertEqual(code, 2)
        self.assertIn("does not fit box b1", err)

    def test_ship_requires_a_product(self):
        code, _, err = self.run_cli("ship", "--box", "b1", "--on", "2026-12-05")
        self.assertEqual(code, 2)

    def test_extra_grams_count(self):
        self.run_cli("ship", "p1", "--box", "b1", "--on", "2026-12-05", "--extra", "200")
        _, out, _ = self.run_cli("report", "--from", "2026-12-01", "--to", "2026-12-31")
        self.assertIn("actual 0.640 kg", out)

    def test_ship_needs_a_box_first(self):
        path = os.path.join(self.dir, "empty.json")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = pb.main(["--data", path, "ship", "p1", "--box", "b1", "--on", "2026-12-05"])
        self.assertEqual(code, 2)
        self.assertIn("no boxes in this book", err.getvalue())


class TestSuggest(BookCase):
    def setUp(self):
        super().setUp()
        self.seed()

    def test_smallest_box_first(self):
        code, out, _ = self.run_cli("suggest", "p1")
        self.assertEqual(code, 0)
        lines = out.strip().splitlines()
        self.assertEqual(lines[0], "for p1 Ceramic mug")
        self.assertEqual(lines[1], "  b1 Small (15x12x12 cm): 39% void, billed 0.440 kg")
        self.assertTrue(lines[2].startswith("  b2 Medium (25x20x15 cm): 82% void, billed 1.500 kg OVERSIZED DIM CHARGED"))

    def test_no_box_fits(self):
        self.run_cli("product", "Long shelf", "--l", "30", "--w", "10", "--h", "5", "--g", "900")
        code, _, err = self.run_cli("suggest", "p3")
        self.assertEqual(code, 2)
        self.assertIn("none of your boxes fits p3", err)

    def test_rotation_fit(self):
        product = {"l": 30, "w": 10, "h": 5}
        self.assertTrue(pb.fits(product, {"l": 31, "w": 11, "h": 9}))
        self.assertFalse(pb.fits(product, {"l": 29, "w": 11, "h": 9}))


class TestReport(BookCase):
    def setUp(self):
        super().setUp()
        self.seed()
        self.run_cli("ship", "p1", "--box", "b1", "--on", "2026-12-05")
        self.run_cli("ship", "p1", "--box", "b2", "--on", "2026-12-08")
        self.run_cli("ship", "p1", "p2", "--box", "b1", "--on", "2026-12-11")

    def test_rows_and_flags(self):
        code, out, _ = self.run_cli("report", "--from", "2026-12-01", "--to", "2026-12-31")
        self.assertEqual(code, 0)
        self.assertIn("s1 2026-12-05 Ceramic mug in Small: 39% void, actual 0.440 kg, dim 0.432 kg, billed 0.440 kg, air 0.000 kg", out)
        self.assertIn("s2 2026-12-08 Ceramic mug in Medium: 82% void, actual 0.500 kg, dim 1.500 kg, billed 1.500 kg, air 1.000 kg  OVERSIZED DIM CHARGED", out)

    def test_totals(self):
        _, out, _ = self.run_cli("report", "--from", "2026-12-01", "--to", "2026-12-31")
        self.assertIn(
            "3 shipments, 1 oversized, 0 tight, 1 dim charged, 1.440 kg actual, 2.440 kg billed, 1.000 kg paid for air, average void 49%",
            out,
        )

    def test_range_filters(self):
        _, out, _ = self.run_cli("report", "--from", "2026-12-06", "--to", "2026-12-09")
        self.assertIn("s2 2026-12-08", out)
        self.assertNotIn("s1 2026-12-05", out)
        self.assertIn("1 shipment,", out)

    def test_empty_range(self):
        _, out, _ = self.run_cli("report", "--from", "2026-01-01", "--to", "2026-01-31")
        self.assertEqual(out, "report 2026-01-01 to 2026-01-31: no shipments in this range\n")

    def test_reversed_range_rejected(self):
        code, _, err = self.run_cli("report", "--from", "2026-12-31", "--to", "2026-12-01")
        self.assertEqual(code, 2)
        self.assertIn("is before --from", err)

    def test_bad_date_rejected(self):
        code, _, err = self.run_cli("report", "--from", "2026-12-1", "--to", "2026-12-31")
        self.assertEqual(code, 2)
        self.assertIn("YYYY-MM-DD", err)


class TestStorage(BookCase):
    def test_corrupt_file_rejected(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("{oops")
        code, _, err = self.run_cli("suggest", "p1")
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", err)

    def test_wrong_version_rejected(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump({"version": 3}, handle)
        code, _, err = self.run_cli("suggest", "p1")
        self.assertEqual(code, 2)
        self.assertIn("version 1 expected", err)

    def test_failed_replace_keeps_the_old_file(self):
        self.seed()
        with open(self.path, encoding="utf-8") as handle:
            before = handle.read()
        real_replace = os.replace

        def boom(src, dst):
            raise OSError("disk full")

        os.replace = boom
        try:
            code, _, err = self.run_cli("box", "Big", "--l", "40", "--w", "30", "--h", "25", "--g", "200")
        finally:
            os.replace = real_replace
        self.assertEqual(code, 2)
        self.assertIn("disk full", err)
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), before)
        self.assertEqual([n for n in os.listdir(self.dir) if n.startswith(".pack-book-")], [])


if __name__ == "__main__":
    unittest.main()
