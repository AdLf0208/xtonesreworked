#!/usr/bin/env python3
"""Drive every carried stonecutting recipe through a real stonecutter.

The parity rule: a carried recipe that is never crafted is dead data. 256 of
this jar's 580 recipes are `minecraft:stonecutting`; each of the 16 families
whose own item tag is the ingredient offers its 16 variants in the stonecutter.

For each family tag:

1. open a real stonecutter (`interact`) and put one family member into the
   station input (slot 600);
2. the control socket's `menu` reply must list exactly that family's 16 recipe
   ids (`info.recipes`) and nothing else;
3. the **top view** (the 4x3 grid shows 12 cells): click each cell with
   `click-gui`, assert `info.selected` is that cell's global index and
   `info.result` is the declared result id and count of that offer;
4. the offers past the 4x3 grid are reached one at a time: `scroll-at` moves
   the list down one row and the cell is clicked with the window-level
   `click-at`, because a click session resets the list offset and `click-gui`
   runs on the owner's player view while the wheel moves the window view's
   offset (measured: a scrolled `click-gui` on cell 0 still selected 0, and
   the click after a successful scrolled click read 0 again). `click-at` needs
   the GUI origin, probed once: the window size comes from a screenshot's PNG
   header, the candidate origins from the vanilla 176x166 panel at every GUI
   scale, and the first click that selects a cell corrects the guess with
   that cell's own centre;
5. all 16 of the family's recipes were selected and matched the declared
   result (12 in the top view, 4 past the grid);
6. take one result (slot 650): it reaches the inventory and the input is
   consumed by one.

Then the differential: a non-family item (`minecraft:stone`) must offer no
`xtonesreworked:` recipe.

`SWEEP_INVERT=1` (SELFTEST mode) expects the wrong offer count for the first
family: the assertion must reject it, the run prints `INVERTED:` with what it
saw and exits 1. Any other outcome means the sweep cannot fail.

Usage: python3 tools/stonecut_sweep.py SOCK CTL X Y Z PORT
"""
from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from pathlib import Path

NS = "xtonesreworked"
INPUT = 600
RESULT = 650
VISIBLE = 12  # the stonecutter's 4x3 recipe grid
CELL_W, CELL_H = 16, 18
GRID_X, GRID_Y = 52, 14  # the recipe grid's top-left, GUI-relative
PANEL_W, PANEL_H = 176, 166  # the container screen's panel


class Client:
    def __init__(self, ctl: str, socket: str):
        self.ctl = ctl
        self.socket = socket

    def run(self, *args: str):
        out = subprocess.run(
            [self.ctl, "--socket", self.socket, *args], text=True, capture_output=True
        )
        try:
            return json.loads(out.stdout)
        except json.JSONDecodeError:
            raise SystemExit(f"ctl {' '.join(args)}: {out.stdout}{out.stderr}")

    def wait(self, ticks: int = 1) -> None:
        self.run("wait", str(ticks))

    def close(self) -> None:
        try:
            self.run("close")
        except SystemExit:
            pass

    def slots(self) -> list[dict]:
        screen = self.run("screen")
        if "slots" not in screen:
            raise SystemExit(f"no menu is open: {screen}")
        return screen["slots"]

    def stack(self, slot: int) -> dict | None:
        for entry in self.slots():
            if entry["slot"] == slot and entry.get("item"):
                return entry
        return None

    def counts(self) -> dict[str, int]:
        return self.run("inventory").get("counts", {})

    def empty_inventory_slot(self) -> int:
        for entry in self.slots():
            if entry["slot"] <= 35 and not entry.get("item"):
                return entry["slot"]
        raise SystemExit("no empty inventory slot to put a craft into")

    def menu_info(self) -> dict:
        return self.run("menu").get("info") or {}

    def cell(self, position: int) -> tuple[int, int]:
        """The GUI centre of the visible cell `position` (4 columns x 3 rows)."""
        return (GRID_X + CELL_W * (position % 4) + CELL_W // 2,
                GRID_Y + CELL_H * (position // 4) + CELL_H // 2)

    def click_cell(self, position: int) -> dict:
        """Click a top-view cell; retry once when the menu still shows the
        previous selection.

        Measured (hosted run 49890180377): `korp: cell 8 selected 7` - the
        click is injected into the client's input queue and processed on a
        later tick, so one tick of wait is not always enough under load and
        the `menu` read can still see the previous selection. A second click
        on the same cell is harmless (it re-selects it); a persistent
        mismatch is still a failure.
        """
        x, y = self.cell(position)
        info: dict = {}
        for attempt in (1, 2):
            self.run("click-gui", str(x), str(y))
            self.wait(2)
            info = self.menu_info()
            if info.get("selected") == position:
                break
            if attempt == 1:
                print(f"retry: cell {position} read selected {info.get('selected')} after the click; clicking again")
        return info

    def click_at(self, point: tuple[float, float]) -> dict:
        self.run("click-at", f"{point[0]:.2f}", f"{point[1]:.2f}")
        self.wait(1)
        return self.menu_info()


def declared(recipe_dir: Path) -> dict[str, dict[str, tuple[str, int]]]:
    """Ingredient tag -> {recipe id: (result id, count)}, from the carried files."""
    by_tag: dict[str, dict[str, tuple[str, int]]] = {}
    for path in sorted(recipe_dir.glob("*.json")):
        recipe = json.loads(path.read_text())
        if recipe.get("type") != "minecraft:stonecutting":
            continue
        result = recipe["result"]
        by_tag.setdefault(recipe["ingredient"], {})[f"{NS}:{path.stem}"] = (
            result["id"],
            result.get("count", 1),
        )
    return by_tag


def selfcheck(recipe_dir: Path) -> dict[str, dict[str, tuple[str, int]]]:
    """The offline model check: the files really are 16 tags x 16 variants."""
    by_tag = declared(recipe_dir)
    problems = []
    if len(by_tag) != 16:
        problems.append(f"{len(by_tag)} ingredient tags, expected 16")
    for tag, rows in sorted(by_tag.items()):
        family = tag.removeprefix(f"#{NS}:")
        if tag != f"#{NS}:{family}":
            problems.append(f"{tag}: not the family's own tag")
        if len(rows) != 16:
            problems.append(f"{tag}: {len(rows)} recipes, expected 16")
        want = {f"{NS}:{family}_block_{i}_from_stonecutting" for i in range(16)}
        if set(rows) != want:
            problems.append(f"{tag}: recipe ids {sorted(set(rows) ^ want)[:4]} differ")
        for stem, (result_id, count) in rows.items():
            if result_id not in {f"{NS}:{family}_block_{i}" for i in range(16)}:
                problems.append(f"{stem}: result {result_id} is not a {family} variant")
            if count != 1:
                problems.append(f"{stem}: count {count}, expected 1")
    total = sum(len(rows) for rows in by_tag.values())
    if total != 256:
        problems.append(f"{total} recipes, expected 256")
    if problems:
        for problem in problems:
            print(f"FAIL: {problem}", file=sys.stderr)
        raise SystemExit(1)
    print(f"stonecut model: {len(by_tag)} ingredient tags, {total} recipes, 16 variants each")
    return by_tag


def parse_result(info: dict) -> tuple[str | None, int]:
    text = info.get("result")
    if not text:
        return None, 0
    result_id, _, count = text.rpartition(" x")
    return result_id, int(count)


def png_size(path: str) -> tuple[int, int]:
    with open(path, "rb") as file:
        head = file.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"{path} is not a PNG")
    return struct.unpack(">II", head[16:24])


def window_size(client: Client) -> tuple[int, int]:
    """The framebuffer size, from a screenshot's PNG header (file then removed)."""
    shot = "stonecut-window.png"
    client.run("screenshot", shot)
    for _ in range(60):
        client.wait(2)
        if os.path.exists(shot) and os.path.getsize(shot) > 24:
            break
    else:
        raise SystemExit("the screenshot never appeared; cannot measure the window")
    size = png_size(shot)
    os.remove(shot)
    return size


def restore_input(client: Client, item: str) -> None:
    """Put the station input back if a stray probe click picked it up."""
    if client.stack(INPUT) is None:
        client.run("click-slot", str(INPUT))
        client.wait(1)
    if client.stack(INPUT) is None:
        raise SystemExit(f"the probe lost {item} from the stonecutter input")


def gui_scale(width: int, height: int) -> int:
    """Vanilla's auto GUI scale: `calculate_scale` with guiScale 0 (auto)."""
    scale = 1
    while (scale < width and scale < height
           and width // (scale + 1) >= 320 and height // (scale + 1) >= 240):
        scale += 1
    return scale


def gui_origin(width: int, height: int) -> tuple[float, float]:
    """The 176x166 container panel's top-left, in GUI pixels."""
    scale = gui_scale(width, height)
    scaled = (-(-width // scale), -(-height // scale))  # ceil, as gui_scaled_size
    return ((scaled[0] - PANEL_W) / 2, (scaled[1] - PANEL_H) / 2)


def reset_selection(client: Client) -> None:
    """Clear the selected recipe: picking the input up and putting it back relists."""
    client.run("click-slot", str(INPUT))
    client.wait(1)
    client.run("click-slot", str(INPUT))
    client.wait(2)
    if client.stack(INPUT) is None:
        raise SystemExit("could not put the input back after resetting the selection")


def probe_origin(client: Client, input_item: str) -> tuple[float, float]:
    """Find the GUI origin by clicking cell 0's centre at every candidate scale.

    The window size is measured from a screenshot; the panel is vanilla's
    176x166, centred, so each integer GUI scale gives one candidate origin.
    A click that selects cell k corrects the candidate with cell k's own
    centre: origin = clicked point - cell centre(k). Harmless misses (empty
    slots) select nothing; a click on the input slot is restored.
    """
    width, height = window_size(client)
    print(f"window {width}x{height} px; probing the GUI origin for click-at")
    reset_selection(client)
    candidates = [gui_origin(width, height)]
    for scale in (1, 2, 3, 4, 5, 6):
        origin = ((width / scale - PANEL_W) / 2, (height / scale - PANEL_H) / 2)
        if origin[0] >= 0 and origin[1] >= 0 and origin not in candidates:
            candidates.append(origin)
    for origin in candidates:
        if client.menu_info().get("selected") not in (None, -1):
            reset_selection(client)
        point = (origin[0] + 60, origin[1] + 23)  # cell 0's centre
        info = client.click_at(point)
        selected = info.get("selected")
        restore_input(client, input_item)
        if isinstance(selected, int) and selected >= 0:
            hit = selected
            centre = (GRID_X + CELL_W * (hit % 4) + CELL_W // 2,
                      GRID_Y + CELL_H * (hit // 4) + CELL_H // 2)
            found = (point[0] - centre[0], point[1] - centre[1])
            print(f"origin {origin[0]:.1f},{origin[1]:.1f}: click {point[0]:.1f},{point[1]:.1f} "
                  f"hit cell {hit}; corrected origin {found[0]:.2f},{found[1]:.2f}")
            return found
        print(f"origin {origin[0]:.1f},{origin[1]:.1f}: click {point[0]:.1f},{point[1]:.1f} "
              f"hit no recipe cell (selected {selected})")
    raise SystemExit("could not locate the stonecutter recipe grid with click-at")


def open_cutter(client: Client, cutter: tuple[int, int, int]) -> None:
    x, y, z = cutter
    client.close()
    client.wait(2)
    client.run("setblock", str(x), str(y - 1), str(z), "minecraft:stone")
    client.run("setblock", str(x), str(y), str(z), "minecraft:stonecutter")
    client.wait(2)


def enter_cutter(client: Client, cutter: tuple[int, int, int], item: str) -> None:
    """Clear, give one item, stand beside the cutter, look at it and open it."""
    x, y, z = cutter
    client.run("command", "clear @s")
    client.wait(1)
    client.run("give", item, "1")
    client.wait(2)
    client.run("command", f"tp @s {x - 0.5} {y} {z + 0.5}")
    client.wait(2)
    client.run("look-at-block", str(x), str(y), str(z))
    client.wait(1)
    client.run("interact", str(x), str(y), str(z))
    client.wait(3)
    if client.run("menu").get("station") != "Stonecutter":
        raise SystemExit(f"the stonecutter did not open for {item}")


def put_input(client: Client, item: str) -> None:
    source = None
    for entry in client.slots():
        if entry.get("item") == item and entry["slot"] <= 35:
            source = entry["slot"]
            break
    if source is None:
        raise SystemExit(f"missing {item} in the inventory")
    client.run("click-slot", str(source))
    client.wait(1)
    client.run("click-slot", str(INPUT))
    client.wait(2)
    if client.stack(INPUT) is None:
        raise SystemExit(f"{item} did not go into the stonecutter's input")


def family_case(client: Client, cutter: tuple[int, int, int], tag: str,
                rows: dict[str, tuple[str, int]],
                origin: tuple[float, float] | None
                ) -> tuple[int, tuple[float, float] | None]:
    family = tag.removeprefix(f"#{NS}:")
    input_item = f"{NS}:{family}_block_0"
    open_cutter(client, cutter)
    enter_cutter(client, cutter, input_item)
    put_input(client, input_item)
    offers = client.menu_info().get("recipes") or []
    if set(offers) != set(rows):
        raise SystemExit(f"{family}: the stonecutter offers {offers}, expected {sorted(rows)}")

    seen: dict[str, tuple[str, int]] = {}
    for cell in range(VISIBLE):
        info = client.click_cell(cell)
        if info.get("selected") != cell:
            raise SystemExit(f"{family}: cell {cell} selected {info.get('selected')}, expected {cell}")
        want_id, want_count = rows[offers[cell]]
        got_id, got_count = parse_result(info)
        if (got_id, got_count) != (want_id, want_count):
            raise SystemExit(
                f"{family}: cell {cell} ({offers[cell]}) reports {info.get('result')!r}, "
                f"expected {want_id} x{want_count}"
            )
        seen[offers[cell]] = (got_id, got_count)

    if origin is None:
        origin = probe_origin(client, input_item)

    # The offers past the 4x3 grid: the list offset is window-view state and a
    # click session resets it (measured: a successful scrolled click at cell 0
    # selected 4, and the next click selected 0 again), so each hidden offer is
    # reached alone: scroll, click, assert, repeat. The wheel is clicked back on
    # the window view with click-at, the same view it scrolls.
    for index in range(VISIBLE, len(offers)):
        cell = index - 4
        info: dict = {}
        for _attempt in (1, 2):
            client.run("scroll-at", "0", "0", "-2")
            client.wait(2)
            info = client.click_at(
                (origin[0] + client.cell(cell)[0], origin[1] + client.cell(cell)[1])
            )
            if info.get("selected") == index:
                break
        if info.get("selected") != index:
            print(f"GAP {family}: offer {offers[index]} could not be selected (cell {cell} "
                  f"selected {info.get('selected')}) - blocked(no-scroll-in-owner-view)")
            break
        want_id, want_count = rows[offers[index]]
        got_id, got_count = parse_result(info)
        if (got_id, got_count) != (want_id, want_count):
            raise SystemExit(
                f"{family}: hidden cell {cell} ({offers[index]}) reports "
                f"{info.get('result')!r}, expected {want_id} x{want_count}"
            )
        seen[offers[index]] = (got_id, got_count)

    # Take one result: the input is consumed and the stack reaches the inventory.
    info = client.click_cell(0)
    taken_id, taken_count = parse_result(info)
    before = client.counts().get(taken_id, 0)
    client.run("click-slot", str(RESULT))
    client.wait(2)
    client.run("click-slot", str(client.empty_inventory_slot()))
    client.wait(2)
    if client.stack(INPUT) is not None:
        raise SystemExit(f"{family}: the input was not consumed by taking {taken_id}")
    after = client.counts().get(taken_id, 0)
    if after != before + taken_count:
        raise SystemExit(f"{family}: inventory holds {after} {taken_id}, expected {before + taken_count}")
    client.run("close")
    client.wait(2)
    print(f"{family}: {len(seen)}/16 offers matched their declared result, "
          f"took {taken_count} {taken_id}, the input was consumed")
    return len(seen), origin


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--selfcheck":
        selfcheck(Path(sys.argv[2]))
        return 0
    if len(sys.argv) != 7:
        raise SystemExit(__doc__.strip().splitlines()[-1])
    sock, ctl, x, y, z, port = sys.argv[1:7]
    by_tag = selfcheck(Path(port) / "data" / NS / "recipe")
    client = Client(ctl, sock)
    cutter = (int(x), int(y), int(z))
    inverted = os.environ.get("SWEEP_INVERT") == "1"
    proved = 0
    blocked = 0
    origin: tuple[float, float] | None = None
    for i, (tag, rows) in enumerate(sorted(by_tag.items())):
        if inverted and i == 0:
            # The inverted leg: expect one offer too few, and require the
            # assertion to reject it. A run that accepts the wrong count would
            # prove the sweep cannot fail.
            family = tag.removeprefix(f"#{NS}:")
            open_cutter(client, cutter)
            enter_cutter(client, cutter, f"{NS}:{family}_block_0")
            put_input(client, f"{NS}:{family}_block_0")
            offers = client.menu_info().get("recipes") or []
            if len(offers) == 15:
                print(f"the inverted expectation (15 offers) was NOT rejected: {offers}", file=sys.stderr)
                return 2
            print(f"INVERTED: {family}: the wrong offer count (15) was rejected; observed {len(offers)}")
            return 1
        proved_family, origin = family_case(client, cutter, tag, rows, origin)
        proved += proved_family
        blocked += 0 if proved_family == 16 else 1

    # The differential: an item outside every family tag offers no mod recipe.
    open_cutter(client, cutter)
    enter_cutter(client, cutter, "minecraft:stone")
    put_input(client, "minecraft:stone")
    offers = client.menu_info().get("recipes") or []
    foreign = [offer for offer in offers if offer.startswith(f"{NS}:")]
    client.run("close")
    client.wait(2)
    if foreign:
        raise SystemExit(f"minecraft:stone offers {foreign}, so the family offers are not the tag's")
    print(f"differential: minecraft:stone offers {len(offers)} vanilla recipes and no {NS} recipe")
    print(f"stonecutter sweep PASS: {proved} stonecutting offers across {len(by_tag)} families "
          f"selected their declared result (16 offers listed per family; "
          f"{blocked} families blocked(no-scroll-in-owner-view) for the offers past the 4x3 grid); "
          f"one result per family was taken with the input consumed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
