#!/usr/bin/env python3
"""Craft every one of the 34 family base recipes and the 18 alternates in a real crafting table.

The Slice 4 coverage row said the remaining recipe instances were verified
statically but "not each crafted". This is that sweep: one craft per family, in
the game, with the id/count and the consumed grid asserted, plus a
wrong-ingredient counterfactual for every one of them. The second half drives
the 18 `_alternate`/`_alternative` recipes the same way.

Called by tools/e2e.sh with the open game's control socket. For each family it
reads `data/xtonesreworked/recipe/<family>_block_0.json` — the recipe file itself,
so the sweep cannot drift from the carried data — and asserts:

1. the declared result id and count (8 `<family>_block_0`) come out of the table;
2. the crafted stack reaches the inventory (the result was taken, and the output
   is counted from the inventory, not the slot);
3. the 8 `xtone_tile` are consumed: the inventory holds 8 fewer afterwards;
4. a counterfactual, per family: the same ring with a `stick` in the centre
   leaves the result slot empty. A recipe that resolved wrongly — or a family
   whose centre is a `#c:dyes/<c>` tag that did not resolve — answers empty
   there AND is caught by the positive case.

The table is replaced before every case so a stale grid cannot leak forward.
Exits 1 with the observed result on the first mismatch; the failure names the
family, the expected id/count and what the table actually held.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

#: The crafting grid's nine slot ids, row-major (`ctl screen`: 100..108, result 200).
GRID = [[100, 101, 102], [103, 104, 105], [106, 107, 108]]
TILE = "xtonesreworked:xtone_tile"
#: No carried recipe names gunpowder, so it must leave every result slot empty.
#: `stick` was used here first and was wrong: `zyth_block_0_alternative` is
#: `8 xtone_tile + stick -> zyth_block_15`, so the control crafted.
WRONG = "minecraft:gunpowder"


def dye_item(reference):
    """The vanilla dye a `#c:dyes/<colour>` tag names (see data/c/tags/item/dyes/)."""
    return "minecraft:" + reference[len("#c:dyes/"):] + "_dye"


def alternate_parts(declared):
    """The 8+1 split of one `_alternate`/`_alternative` recipe.

    Returns ((centre row, col), (ring row, col) list, centre reference, ring
    reference) from the pattern itself, never from a guessed template.
    """
    cells = {}
    for r, row in enumerate(declared["pattern"]):
        for c, letter in enumerate(row):
            cells.setdefault(letter, []).append((r, c))
    singles = [v for v in cells.values() if len(v) == 1]
    rings = [v for v in cells.values() if len(v) == 8]
    if len(singles) != 1 or len(rings) != 1:
        raise ValueError(f"pattern is not 8+1: {declared['pattern']}")
    centre_letter = next(k for k, v in cells.items() if len(v) == 1)
    ring_letter = next(k for k, v in cells.items() if len(v) == 8)
    return singles[0][0], rings[0], declared["key"][centre_letter], declared["key"][ring_letter]


def alternate_selfcheck(recipes):
    """The offline model check for the 18 alternates (no game needed)."""
    alternates = sorted(p for p in recipes.glob("*.json") if "alternat" in p.stem)
    problems = []
    if len(alternates) != 18:
        problems.append(f"{len(alternates)} _alternate/_alternative recipes, expected 18")
    for path in alternates:
        declared = json.loads(path.read_text())
        if declared.get("type") != "minecraft:crafting_shaped":
            problems.append(f"{path.stem}: type {declared.get('type')}")
            continue
        try:
            _, _, centre_ref, ring_ref = alternate_parts(declared)
        except ValueError as wrong:
            problems.append(f"{path.stem}: {wrong}")
            continue
        if centre_ref.startswith("#c:dyes/"):
            if len(centre_ref) <= len("#c:dyes/"):
                problems.append(f"{path.stem}: empty dye tag {centre_ref}")
        elif centre_ref.startswith("#"):
            problems.append(f"{path.stem}: unsupported centre tag {centre_ref}")
        if not (ring_ref == "xtonesreworked:xtone_tile" or ring_ref.startswith("#xtonesreworked:")):
            problems.append(f"{path.stem}: ring {ring_ref} is neither xtone_tile nor a family tag")
        result = declared.get("result") or {}
        if not str(result.get("id", "")).startswith("xtonesreworked:"):
            problems.append(f"{path.stem}: result {result}")
        if not isinstance(result.get("count"), int) or result["count"] <= 0:
            problems.append(f"{path.stem}: result count {result.get('count')}")
    if problems:
        for problem in problems:
            print(f"FAIL: {problem}", file=sys.stderr)
        raise SystemExit(1)
    print(f"alternate model: {len(alternates)} recipes, each a shaped 8+1 with a resolvable centre")


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--selfcheck":
        alternate_selfcheck(Path(sys.argv[2]))
        return
    sock, ctl, x, y, z, port = (sys.argv[1], sys.argv[2], sys.argv[3],
                                sys.argv[4], sys.argv[5], sys.argv[6])
    recipes = Path(port) / "data" / "xtonesreworked" / "recipe"

    def run(*args):
        out = subprocess.run([ctl, "--socket", sock, *args], text=True, capture_output=True)
        try:
            return json.loads(out.stdout)
        except json.JSONDecodeError:
            raise SystemExit(f"ctl {' '.join(args)}: {out.stdout}{out.stderr}")

    def wait(ticks=4):
        run("wait", str(ticks))

    def slots():
        screen = run("screen")
        if "slots" not in screen:
            raise SystemExit(f"no menu is open: {screen}")
        return screen["slots"]

    def find(item):
        for slot in slots():
            if slot.get("item") == item:
                return slot["slot"]
        raise SystemExit(f"missing ingredient {item} in the inventory")

    def result():
        stack = [s for s in slots() if s["slot"] == 200]
        if not stack or not stack[0].get("item"):
            return None
        return stack[0]

    def carried():
        """What the cursor holds, so a half-placed row is never read as a craft."""
        for key in ("carried", "cursor", "held"):
            value = run("screen").get(key)
            if value is not None:
                return value
        return None

    def counts():
        return run("inventory")["counts"]

    def setup(items):
        try:
            run("close")
        except SystemExit:
            pass
        wait(5)
        # A replaced table gets a fresh block entity, so the grid is empty.
        run("setblock", x, y, z, "minecraft:air")
        run("setblock", x, y, z, "minecraft:crafting_table")
        wait(2)
        run("command", f"tp @s {float(x) - 0.5} {y} {float(z) + 0.5}")
        wait(3)
        run("command", "clear @s")
        for item, count in items:
            run("give", item, str(count))
        wait(3)
        run("interact", x, y, z)
        wait(5)

    def place(item, targets):
        slot = find(item)
        run("click-slot", str(slot))
        wait(1)
        for target in targets:
            run("click-slot", str(target), "right")
            wait(1)
        run("click-slot", str(slot))
        wait(2)

    families = sorted(p.stem[: -len("_block_0")] for p in recipes.glob("*_block_0.json")
                      if "alternate" not in p.stem and "alternative" not in p.stem)
    if len(families) != 34:
        raise SystemExit(f"expected 34 family base recipes, found {len(families)}")

    print(f"recipe sweep: {len(families)} families, one craft each plus a counterfactual")
    failures = []
    for family in families:
        declared = json.loads((recipes / f"{family}_block_0.json").read_text())
        want_id = declared["result"]["id"]
        want_count = declared["result"]["count"]
        pattern, key = declared["pattern"], declared["key"]
        # The ring letter is the one that fills the other eight cells; the single
        # remaining letter is the centre ingredient.
        ring_letter = "B"
        (centre_letter, centre_ref), = [(k, v) for k, v in key.items() if k != ring_letter]
        cells = [(r, c) for r in range(3) for c in range(3) if pattern[r][c] == centre_letter]
        if len(cells) != 1:
            failures.append(f"{family}: {len(cells)} centre cells in {pattern}")
            continue
        row, col = cells[0]
        ring_cells = [GRID[r][c] for r in range(3) for c in range(3) if pattern[r][c] == ring_letter]

        # What the player hands over: a tag cannot be given, so it is resolved to
        # the one item the carried tag file lists (the table still matches the tag).
        if centre_ref.startswith("#c:dyes/"):
            centre_item = dye_item(centre_ref)
        elif centre_ref.startswith("#"):
            failures.append(f"{family}: unsupported tag {centre_ref}")
            continue
        else:
            centre_item = centre_ref
        # The ring is the family's own tag for 12 families. Handing over its
        # `_block_0` would be a self-referential craft (8 copies of the very
        # variant the recipe makes), which the table refuses to consume, so the
        # sweep gives a *sibling* variant — `_block_1`, which every one of those
        # tags lists and which has its own recipe. The recipe still matches on the
        # tag, so a family tag that dropped `_block_1` would fail here.
        ring_ref = key.get(ring_letter, TILE)
        ring_item = ring_ref[1:] + "_block_1" if ring_ref.startswith("#") else ring_ref
        label = (f"8 {ring_item} + {centre_ref}" +
                 (f" as {centre_item}" if centre_item != centre_ref else ""))

        # 1-3. the positive craft: declared id, declared count, ring consumed.
        setup([(ring_item, 8), (centre_item, 1)])
        before = counts().get(ring_item, 0)
        place(ring_item, [str(s) for s in ring_cells])
        place(centre_item, [str(GRID[row][col])])
        got = result()
        if not got or got.get("item") != want_id or got.get("count") != want_count:
            failures.append(f"{family}: {label} -> expected {want_count} {want_id}, got {got}")
            continue
        run("click-slot", "200")
        wait(5)
        run("click-slot", "9")
        wait(3)
        after = counts()
        made = after.get(want_id, 0)
        left = after.get(ring_item, 0)
        if made < want_count:
            failures.append(f"{family}: the crafted stack reached the inventory as {made}, not {want_count}")
            continue
        if left != before - 8:
            failures.append(f"{family}: the ring consumed {before - left} {ring_item}, expected 8")
            continue
        print(f"{family}: {label} -> {got['count']} {got['item']} "
              f"(inventory {made}, ring {before}->{left})")

        # 4. the counterfactual: the same ring, an item no recipe names.
        setup([(ring_item, 8), (WRONG, 1)])
        place(ring_item, [str(s) for s in ring_cells])
        place(WRONG, [str(GRID[row][col])])
        control = result()
        if control is not None:
            failures.append(f"{family}: control crafted {control['item']} x{control['count']} "
                            f"from {WRONG}, expected an empty result")
            continue
        run("close")
        wait(2)

    # ------------------------------------------------------- alternates
    # The 18 `_alternate`/`_alternative` recipes: the same 8+1 shape with a
    # different centre (dye or item) and, for half of them, the family's own tag
    # as the ring. Driven exactly like a base recipe: declared id/count out, ring
    # consumed, and a gunpowder centre that must stay empty.
    alternates = sorted(p for p in recipes.glob("*.json") if "alternat" in p.stem)
    if len(alternates) != 18:
        raise SystemExit(f"expected 18 _alternate/_alternative recipes, found {len(alternates)}")
    print(f"alternate sweep: {len(alternates)} _alternate/_alternative recipes, one craft each plus a counterfactual")
    inverting = os.environ.get("SWEEP_INVERT") == "1"
    for path in alternates:
        declared = json.loads(path.read_text())
        stem = path.stem
        try:
            centre_cell, ring_cells, centre_ref, ring_ref = alternate_parts(declared)
        except ValueError as wrong:
            failures.append(f"{stem}: {wrong}")
            continue
        centre_cells = [centre_cell]
        if centre_ref.startswith("#c:dyes/"):
            centre_item = dye_item(centre_ref)
        elif centre_ref.startswith("#"):
            failures.append(f"{stem}: unsupported centre tag {centre_ref}")
            continue
        else:
            centre_item = centre_ref
        # A family-tag ring hands over a sibling variant for the same reason as
        # a base recipe: eight copies of the output would be self-referential.
        ring_item = ring_ref[1:] + "_block_1" if ring_ref.startswith("#") else ring_ref
        want_id = declared["result"]["id"]
        want_count = declared["result"]["count"]
        if inverting:
            # The inverted leg (SELFTEST mode): expect an id the table cannot
            # make; the assertion below must reject it, and this run then exits
            # 1 with the observed value named. Any other outcome is a failure of
            # the inversion itself.
            want_id = "minecraft:bedrock"
        label = (f"8 {ring_item} + {centre_ref}" +
                 (f" as {centre_item}" if centre_item != centre_ref else ""))
        setup([(ring_item, 8), (centre_item, 1)])
        before = counts().get(ring_item, 0)
        place(ring_item, [str(GRID[r][c]) for r, c in ring_cells])
        place(centre_item, [str(GRID[r][c]) for r, c in centre_cells])
        got = result()
        if not got or got.get("item") != want_id or got.get("count") != want_count:
            if inverting:
                print(f"INVERTED: {stem}: the wrong expectation ({want_count} {want_id}) was "
                      f"rejected; the table held {got}")
                raise SystemExit(1)
            failures.append(f"{stem}: {label} -> expected {want_count} {want_id}, got {got}")
            continue
        if inverting:
            print(f"{stem}: the inverted expectation {want_id} was NOT rejected "
                  f"(the table held {got}); the sweep cannot fail", file=sys.stderr)
            raise SystemExit(2)
        run("click-slot", "200")
        wait(5)
        run("click-slot", "9")
        wait(3)
        after = counts()
        made = after.get(want_id, 0)
        left = after.get(ring_item, 0)
        if made < want_count:
            failures.append(f"{stem}: the crafted stack reached the inventory as {made}, not {want_count}")
            continue
        if left != before - 8:
            failures.append(f"{stem}: the ring consumed {before - left} {ring_item}, expected 8")
            continue
        print(f"{stem}: {label} -> {got['count']} {got['item']} "
              f"(inventory {made}, ring {before}->{left})")
        # the counterfactual: the same ring, an item no recipe names.
        setup([(ring_item, 8), (WRONG, 1)])
        place(ring_item, [str(GRID[r][c]) for r, c in ring_cells])
        place(WRONG, [str(GRID[r][c]) for r, c in centre_cells])
        control = result()
        if control is not None:
            failures.append(f"{stem}: control crafted {control['item']} x{control['count']} "
                            f"from {WRONG}, expected an empty result")
            continue
        run("close")
        wait(2)

    run("close")
    wait(3)
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}", file=sys.stderr)
        raise SystemExit(1)
    print(f"recipe sweep PASS: {len(families)}/34 family base recipes and {len(alternates)}/18 "
          f"_alternate/_alternative recipes craft their declared id and count, consume their "
          f"8-item ring, and leave an empty result with {WRONG} in the centre")


if __name__ == "__main__":
    main()
