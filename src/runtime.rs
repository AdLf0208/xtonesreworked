//! The flat lamp's facing rule — pure, no game access, unit-tested by `cargo test`.
//!
//! Upstream `FlatLamp.getStateForPlacement` sets `facing` to
//! `context.getNearestLookingDirection().getOpposite()`, and the plate shape sits
//! on the `facing` side, so a lamp clicked by a player looking north is placed
//! with `facing=south` (the plate toward the player). [`nearest_look`] is a
//! faithful port of this pin's `Direction.orderedByNearest(entity)[0]`
//! (`horizon/crates/horizon-world/src/level/place.rs:82`), and [`lamp_facing`]
//! takes its opposite. [`placement_state`] is the block-state string the game
//! parses back, so the whole rule — angles to state — is provable without a
//! running game.

/// The id of the carried block this rule answers for.
pub const LAMP: &str = "xtonesreworked:flat_lamp";

/// The six directions a lamp's plate can face (the `facing` property values).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Facing {
    /// The plate is on the bottom face.
    Down,
    /// The plate is on the top face.
    Up,
    /// The plate is on the north face (`-Z`).
    North,
    /// The plate is on the south face (`+Z`).
    South,
    /// The plate is on the west face (`-X`).
    West,
    /// The plate is on the east face (`+X`).
    East,
}

impl Facing {
    /// The value the blockstate's `facing` property takes.
    pub const fn name(self) -> &'static str {
        match self {
            Self::Down => "down",
            Self::Up => "up",
            Self::North => "north",
            Self::South => "south",
            Self::West => "west",
            Self::East => "east",
        }
    }

    /// The direction facing the other way, as `Direction.opposite` does.
    pub const fn opposite(self) -> Self {
        match self {
            Self::Down => Self::Up,
            Self::Up => Self::Down,
            Self::North => Self::South,
            Self::South => Self::North,
            Self::West => Self::East,
            Self::East => Self::West,
        }
    }
}

/// The direction a placer with these view angles looks along, rounded to the
/// nearest axis: `Direction.orderedByNearest(entity)[0]`, ported branch for
/// branch from `place.rs:82`, with `std`'s sine and cosine in place of the
/// game's own table (the two differ only at an exact axis boundary).
///
/// `yaw` and `pitch` are degrees: yaw 0 looks south, 90 west, 180 north, 270
/// east, and pitch 90 looks straight down.
#[must_use]
pub fn nearest_look(yaw: f32, pitch: f32) -> Facing {
    let pitch_rad = f64::from(pitch) * (std::f64::consts::PI / 180.0);
    let yaw_rad = -f64::from(yaw) * (std::f64::consts::PI / 180.0);
    let pitch_sin = pitch_rad.sin();
    let pitch_cos = pitch_rad.cos();
    let yaw_sin = yaw_rad.sin();
    let yaw_cos = yaw_rad.cos();
    let x_pos = yaw_sin > 0.0;
    let y_pos = pitch_sin < 0.0;
    let z_pos = yaw_cos > 0.0;
    let x_yaw = if x_pos { yaw_sin } else { -yaw_sin };
    let y_mag = if y_pos { -pitch_sin } else { pitch_sin };
    let z_yaw = if z_pos { yaw_cos } else { -yaw_cos };
    let x_mag = x_yaw * pitch_cos;
    let z_mag = z_yaw * pitch_cos;
    let ax = if x_pos { Facing::East } else { Facing::West };
    let ay = if y_pos { Facing::Up } else { Facing::Down };
    let az = if z_pos { Facing::South } else { Facing::North };
    // Only the game's first entry is needed, so the two branches whose first
    // entry is the same are folded (the table's remaining five are the
    // opposites of these three, in the game's order).
    if x_yaw > z_yaw {
        if y_mag > x_mag { ay } else { ax }
    } else if y_mag > z_mag {
        ay
    } else {
        az
    }
}

/// The `facing` a lamp placed by a placer with these view angles takes: the
/// opposite of the nearest looking direction, which puts the plate toward the
/// placer.
#[must_use]
pub fn lamp_facing(yaw: f32, pitch: f32) -> Facing {
    nearest_look(yaw, pitch).opposite()
}

/// The state the game is asked to place: the block's own default state with
/// `facing` set, which leaves `lit=false` as the default does.
#[must_use]
pub fn placement_state(facing: Facing) -> String {
    format!("{LAMP}[facing={}]", facing.name())
}

/// One family's base recipe, exactly as `data/xtonesreworked/recipe/<family>_block_0.json`
/// declares it.
///
/// The 34 base recipes are **not** one shape repeated: the ring is
/// `xtonesreworked:xtone_tile` for 22 families but `#xtonesreworked:<family>` for the
/// 12 that refine their own variant set, the centre ingredient is an item for twelve
/// families and a `#c:dyes/<colour>` tag for twenty-two, and one recipe (`lave`) puts
/// the centre on the bottom row rather than the middle. The sweep therefore carries
/// the *declaration* — ring, centre spelling and centre cell — and not a guessed
/// template, so a wrong assumption fails the craft in game instead of the fixture.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct FamilyRecipe {
    /// The family id; the output is `xtonesreworked:<family>_block_0`.
    pub family: &'static str,
    /// The recipe's `key` letter for its single non-ring ingredient.
    pub key: char,
    /// What that letter names: an item id, or a `#tag` the game has to resolve.
    pub centre: &'static str,
    /// What the ring letter `B` names: `xtone_tile`, or the family's own item tag.
    pub ring: &'static str,
    /// The 0-based `(row, column)` of the centre ingredient in the 3x3 pattern.
    pub centre_cell: (u8, u8),
}

/// `xtone_tile`, the shared ring of the 22 families that do not refine their own set.
pub const TILE: &str = "xtonesreworked:xtone_tile";

/// The 34 base recipes, in the order upstream registers the families.
///
/// `M`/`S`/`C`/`G` are the key letters the recipe files use; only the letter of
/// the non-`B` entry matters, and it is carried so the table's shape is the file's.
pub const FAMILY_RECIPES: [FamilyRecipe; 34] = [
    family("agon", 'S', "minecraft:stone_slab", TILE, (1, 1)),
    family("azur", 'S', "#c:dyes/blue", TILE, (1, 1)),
    family("bitt", 'C', "minecraft:coal", TILE, (1, 1)),
    family("cray", 'C', "minecraft:clay", TILE, (1, 1)),
    family("fort", 'C', "minecraft:brick", TILE, (1, 1)),
    family("glaxx", 'G', "minecraft:glass", TILE, (1, 1)),
    family("iszm", 'S', "minecraft:stone", TILE, (1, 1)),
    family("jelt", 'S', "#c:dyes/orange", TILE, (1, 1)),
    family("korp", 'S', "minecraft:gravel", TILE, (1, 1)),
    family("kryp", 'S', "minecraft:dirt", TILE, (1, 1)),
    family("lair", 'S', "minecraft:netherrack", TILE, (1, 1)),
    // The one recipe whose centre sits on the bottom row.
    family("lave", 'C', "#c:dyes/blue", TILE, (2, 1)),
    family("mint", 'C', "#c:dyes/lime", TILE, (1, 1)),
    family(
        "myst",
        'C',
        "#c:dyes/yellow",
        "#xtonesreworked:myst",
        (1, 1),
    ),
    family("reds", 'C', "#c:dyes/red", TILE, (1, 1)),
    family("reed", 'C', "minecraft:sugar_cane", TILE, (1, 1)),
    family("roen", 'C', "minecraft:sand", TILE, (1, 1)),
    family("sols", 'C', "#c:dyes/yellow", TILE, (1, 1)),
    family("sync", 'C', "#c:dyes/green", TILE, (1, 1)),
    family("tank", 'C', "#c:dyes/gray", TILE, (1, 1)),
    family("vect", 'C', "#c:dyes/black", TILE, (1, 1)),
    family("vena", 'C', "minecraft:cobbled_deepslate", TILE, (1, 1)),
    family("zane", 'C', "#c:dyes/white", "#xtonesreworked:zane", (1, 1)),
    family("zech", 'C', "#c:dyes/white", "#xtonesreworked:zech", (1, 1)),
    family("zest", 'C', "#c:dyes/white", "#xtonesreworked:zest", (1, 1)),
    family("zeta", 'C', "#c:dyes/white", "#xtonesreworked:zeta", (1, 1)),
    family("zion", 'C', "#c:dyes/white", "#xtonesreworked:zion", (1, 1)),
    family("zkul", 'C', "#c:dyes/white", "#xtonesreworked:zkul", (1, 1)),
    family("zoea", 'C', "#c:dyes/white", "#xtonesreworked:zoea", (1, 1)),
    family("zome", 'C', "#c:dyes/white", "#xtonesreworked:zome", (1, 1)),
    family("zone", 'C', "#c:dyes/white", "#xtonesreworked:zone", (1, 1)),
    family("zorg", 'C', "#c:dyes/white", "#xtonesreworked:zorg", (1, 1)),
    family("ztyl", 'C', "#c:dyes/light_gray", TILE, (1, 1)),
    family("zyth", 'C', "#c:dyes/white", "#xtonesreworked:zyth", (1, 1)),
];

/// A `const`-constructible [`FamilyRecipe`] for [`FAMILY_RECIPES`].
const fn family(
    family: &'static str,
    key: char,
    centre: &'static str,
    ring: &'static str,
    centre_cell: (u8, u8),
) -> FamilyRecipe {
    FamilyRecipe {
        family,
        key,
        centre,
        ring,
        centre_cell,
    }
}

/// The vanilla dye a `#c:dyes/<colour>` reference names, or `None` for an item id.
///
/// One entry per carried tag: `data/c/tags/item/dyes/<colour>.json` lists exactly
/// `minecraft:<colour>_dye` for all sixteen colours.
#[must_use]
pub fn dye_item(reference: &str) -> Option<&'static str> {
    let colour = reference.strip_prefix("#c:dyes/")?;
    Some(match colour {
        "black" => "minecraft:black_dye",
        "blue" => "minecraft:blue_dye",
        "brown" => "minecraft:brown_dye",
        "cyan" => "minecraft:cyan_dye",
        "gray" => "minecraft:gray_dye",
        "green" => "minecraft:green_dye",
        "light_blue" => "minecraft:light_blue_dye",
        "light_gray" => "minecraft:light_gray_dye",
        "lime" => "minecraft:lime_dye",
        "magenta" => "minecraft:magenta_dye",
        "orange" => "minecraft:orange_dye",
        "pink" => "minecraft:pink_dye",
        "purple" => "minecraft:purple_dye",
        "red" => "minecraft:red_dye",
        "white" => "minecraft:white_dye",
        "yellow" => "minecraft:yellow_dye",
        _ => return None,
    })
}

impl FamilyRecipe {
    /// The concrete item the sweep hands to the table for `centre`.
    ///
    /// A `#c:dyes/<colour>` tag resolves to the one vanilla dye the carried tag
    /// file lists, because `give` cannot hand over a tag and there is no "stack of
    /// a tag". The recipe still matches on the tag, so a broken convention tag fails
    /// the craft rather than being papered over here.
    #[must_use]
    pub fn centre_item(self) -> &'static str {
        dye_item(self.centre).unwrap_or(self.centre)
    }

    /// The concrete item the sweep hands to the table for the ring.
    ///
    /// An `xtone_tile` ring is its own item. A `#xtonesreworked:<family>` ring resolves
    /// to a **sibling** variant, `<family>_block_1`, never the `_block_0` the recipe
    /// itself makes: a ring of eight copies of the output is self-referential and the
    /// table refuses to consume it (measured in game — 12 families, "consumed 0").
    /// Every one of those twelve tags lists `_block_1`, so it is a real member.
    #[must_use]
    pub fn ring_item(self) -> String {
        match self.ring.strip_prefix('#') {
            Some(tag) => format!("{tag}_block_1"),
            None => self.ring.to_owned(),
        }
    }

    /// The item the recipe yields: eight `<family>_block_0`.
    #[must_use]
    pub fn output(self) -> String {
        format!("xtonesreworked:{}_block_0", self.family)
    }

    /// The count every base recipe declares (`result.count` is 8 for all 34).
    #[must_use]
    pub const fn output_count(self) -> u32 {
        8
    }

    /// The flat index of the centre cell in a row-major 3x3 grid.
    #[must_use]
    pub const fn centre_index(self) -> usize {
        (self.centre_cell.0 as usize) * 3 + (self.centre_cell.1 as usize)
    }
}

/// The whole sweep: every family's base recipe, in registration order.
#[must_use]
pub fn family_sweep() -> &'static [FamilyRecipe] {
    &FAMILY_RECIPES
}

/// An item the sweep may put in the centre as a *counterfactual*.
///
/// No carried recipe names gunpowder — not as a key, not as a stonecutting
/// ingredient — so a ring with gunpowder in the centre must leave the result slot
/// empty for every one of the 34. This replaces the earlier `stick`, which was a
/// real key: `zyth_block_0_alternative` is `8 xtone_tile + stick -> zyth_block_15`,
/// so a stick counterfactual crafted something and failed the sweep for a reason
/// that was not about the family under test.
pub const COUNTERFACTUAL_ITEM: &str = "minecraft:gunpowder";

/// The sweep's own tests: the encoded table must stay the recipe files' table.
#[cfg(test)]
mod sweep_tests {
    use super::*;

    /// All 34 families, each with one base recipe, in registration order.
    #[test]
    fn the_sweep_names_all_34_families() {
        let rows = family_sweep();
        assert_eq!(rows.len(), 34, "34 families");
        let mut seen = std::collections::BTreeSet::new();
        for row in rows {
            assert!(seen.insert(row.family), "{} appears twice", row.family);
            assert_eq!(
                row.output(),
                format!("xtonesreworked:{}_block_0", row.family)
            );
            assert_eq!(row.output_count(), 8);
        }
        assert_eq!(seen.len(), 34);
    }

    /// The centre ingredient is carried in the *spelling the recipe declares*:
    /// twenty-two families key a `#c:dyes/<c>` tag, the other twelve one vanilla
    /// item. A sweep that resolved the tag to a dye would hide a broken
    /// convention tag, so the tag text is what the table must resolve.
    #[test]
    fn tagged_families_keep_their_tag_and_the_rest_keep_their_item() {
        let tagged = family_sweep()
            .iter()
            .filter(|r| r.centre.starts_with('#'))
            .count();
        assert_eq!(tagged, 22, "22 of the 34 key a c:dyes tag");
        for row in family_sweep() {
            assert!(
                row.centre.starts_with('#') || row.centre.starts_with("minecraft:"),
                "{}: {} is neither a tag nor a vanilla item",
                row.family,
                row.centre
            );
        }
        let agon = family_sweep()
            .iter()
            .find(|r| r.family == "agon")
            .expect("agon");
        assert_eq!(agon.key, 'S');
        assert_eq!(agon.centre, "minecraft:stone_slab");
        let glaxx = family_sweep()
            .iter()
            .find(|r| r.family == "glaxx")
            .expect("glaxx");
        assert_eq!(glaxx.centre, "minecraft:glass");
        let ztyl = family_sweep()
            .iter()
            .find(|r| r.family == "ztyl")
            .expect("ztyl");
        assert_eq!(ztyl.centre, "#c:dyes/light_gray");
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A lamp clicked by a player looking north must face south, toward the
    /// player — the two e2e clicks (a north-looking one, then a west-looking one
    /// on an east post) must not both read the declared default.
    #[test]
    fn a_placed_lamp_faces_the_placer() {
        assert_eq!(lamp_facing(180.0, 0.0), Facing::South, "looking north");
        assert_eq!(lamp_facing(90.0, 0.0), Facing::East, "looking west");
        assert_eq!(lamp_facing(0.0, 0.0), Facing::North, "looking south");
        assert_eq!(lamp_facing(270.0, 0.0), Facing::West, "looking east");
    }

    /// The e2e aims slightly down at the clicked face (about -20 degrees); the
    /// vertical component must not take the answer over.
    #[test]
    fn a_slightly_downward_aim_still_takes_the_horizontal_axis() {
        assert_eq!(lamp_facing(180.0, -20.0), Facing::South);
        assert_eq!(lamp_facing(90.0, -20.0), Facing::East);
    }

    /// Looking straight down or up puts the plate on the floor or the ceiling,
    /// as `orderedByNearest` answers the vertical axis.
    #[test]
    fn a_steep_aim_faces_up_or_down() {
        assert_eq!(lamp_facing(180.0, 90.0), Facing::Up, "looking down");
        assert_eq!(lamp_facing(180.0, -90.0), Facing::Down, "looking up");
    }

    /// The state string is the one the game parses: the block id, `facing` set,
    /// `lit` left at the declaration's default.
    #[test]
    fn the_placement_state_names_the_block_and_the_facing() {
        assert_eq!(
            placement_state(Facing::South),
            "xtonesreworked:flat_lamp[facing=south]"
        );
        assert_eq!(
            placement_state(Facing::Up),
            "xtonesreworked:flat_lamp[facing=up]"
        );
        for facing in [
            Facing::Down,
            Facing::Up,
            Facing::North,
            Facing::South,
            Facing::West,
            Facing::East,
        ] {
            assert_eq!(facing.name(), facing.opposite().opposite().name());
            assert_ne!(facing.name(), facing.opposite().name());
        }
    }
}
