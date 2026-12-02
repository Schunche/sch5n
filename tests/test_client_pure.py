# Copyright (c) 2026 Schunche
"""Client code that does not need a window: layout, camera, atlas packing."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from sch5n.client.assets import (
    add_block_textures,
    fit_to_tile,
    frame_files,
    layer_tiles,
    tile_name,
)
from sch5n.client.camera import (
    DEAD_ZONE_Y,
    LOOK_AHEAD_TICKS,
    MAX_LEAD,
    MAX_ZOOM,
    SHAKE_SCALE,
    SHAKE_TICKS,
    Camera,
    quake,
)
from sch5n.client.hud import LineKind, TooltipLine, item_tooltip, tooltip_rect
from sch5n.client.render.atlas import (
    AtlasBuilder,
    Region,
    next_power_of_two,
    pack_shelves,
)
from sch5n.client.render.image import apply_colorkey, load_rgba
from sch5n.client.render.text import Anchor, anchored
from sch5n.client.style import Style
from sch5n.client.ui import (
    SLOT_PIXELS,
    Align,
    GridLayout,
    InventoryLayout,
    aligned_rect,
    button_at,
    button_rows,
    hit_button,
)
from sch5n.game.config import (
    AnimationClip,
    GameConfig,
    GameMode,
    ShakeLevel,
    load_model,
)
from sch5n.game.content import Content, load_animations, load_ui
from sch5n.game.inventory import Inventory, ItemStack
from sch5n.game.player import Player
from sch5n.utility import path

ATLAS_WIDTH = 256
PADDING = 1
OPAQUE = 255


@pytest.fixture(scope="module")
def ui() -> Style:
    """Load the real GUI style.

    Returns:
        Style: The style from `ui.json` with its default theme.

    """
    config = load_ui(path.DATA_DIR)
    return Style(config, config.default_theme)


def test_camera_roundtrip_and_zoom() -> None:
    """Screen positions map to world positions, also while zooming."""
    screen = (200, 100)
    cam = Camera.showing_top_left((100, 50), screen)
    assert cam.screen_to_world((10, 20), screen) == (110, 70)
    cam.zoom_at(2.0, (100, 100), screen)
    assert cam.screen_to_world((100, 100), screen) == pytest.approx((200, 150))
    cam.zoom = 100
    assert cam.zoom == MAX_ZOOM


def test_camera_follow_converges() -> None:
    """Following a point eventually centers it on screen."""
    cam = Camera()
    for _ in range(500):
        cam.follow((1000, 1000), 0.05)
    assert cam.top_left((200, 100)) == pytest.approx((900, 950))
    assert cam.view((200, 100)).center == pytest.approx((1000, 1000))


def test_camera_keeps_its_center_when_resized() -> None:
    """A bigger or smaller window shows more or less around the same point."""
    cam = Camera((500, 300))
    for screen in ((800, 600), (1920, 1080), (640, 360)):
        assert cam.view(screen).center == pytest.approx((500, 300))
        assert cam.screen_to_world(
            (screen[0] / 2, screen[1] / 2), screen
        ) == pytest.approx((500, 300))


def test_pack_shelves_no_overlap() -> None:
    """Packed rectangles stay inside the area and keep their padding apart."""
    rng = np.random.default_rng(0)
    sizes = {
        i: (int(rng.integers(1, 60)), int(rng.integers(1, 60)))
        for i in range(200)
    }
    positions, height = pack_shelves(sizes, ATLAS_WIDTH, padding=PADDING)
    rects = [(*positions[k], *sizes[k]) for k in sizes]
    for i, (x, y, w, h) in enumerate(rects):
        assert x >= PADDING
        assert y >= PADDING
        assert x + w <= ATLAS_WIDTH - PADDING
        assert y + h <= height - PADDING
        for x2, y2, w2, h2 in rects[i + 1 :]:
            assert (
                x + w + 1 <= x2
                or x2 + w2 + 1 <= x
                or y + h + 1 <= y2
                or y2 + h2 + 1 <= y
            )


def test_pack_rejects_too_wide() -> None:
    """An image wider than the atlas is an error."""
    with pytest.raises(ValueError, match="does not fit"):
        pack_shelves({"a": (300, 1)}, 256)


@pytest.mark.parametrize(
    ("height", "width", "factor"),
    [(16, 16, 2), (12, 20, 3), (32, 32, 1), (48, 40, 1), (8, 64, 4)],
)
def test_textures_of_any_size_cover_a_tile(
    height: int, width: int, factor: int
) -> None:
    """Pixels are copied whole, enlarged evenly and cropped around."""
    source = np.arange(height * width * 4, dtype=np.int32).reshape(
        height, width, 4
    )
    tile = fit_to_tile(source, 32)
    assert tile.shape == (32, 32, 4)
    top = (height * factor - 32) // 2
    left = (width * factor - 32) // 2
    for y, x in ((0, 0), (13, 7), (31, 31)):
        expected = source[(top + y) // factor, (left + x) // factor]
        np.testing.assert_array_equal(tile[y, x], expected)


def test_layers_draw_over_each_other() -> None:
    """Upper layers hide lower ones only where they are opaque."""
    clear, red, blue = (0, 0, 0, 0), (255, 0, 0, 255), (0, 0, 255, 255)
    below = np.array([[red, red, clear, clear]], np.uint8)
    above = np.array([[blue, clear, blue, clear]], np.uint8)
    expected = np.array([[blue, red, blue, clear]], np.uint8)
    np.testing.assert_array_equal(layer_tiles([below, above]), expected)


def test_leafy_log_is_composed_of_log_and_leaves(content: Content) -> None:
    """The leafy log has no art of its own: leaves are drawn on the log."""
    log, leaf, leafy = (
        content.blocks.by_name(name).spec.textures[0]
        for name in ("oak_log", "oak_leaf", "oak_log_leaf")
    )
    assert leafy == (log, leaf)
    key = load_animations(path.DATA_DIR).transparent_color
    builder: AtlasBuilder[str] = AtlasBuilder()
    keys = add_block_textures(builder, path.TEXTURES_DIR, content, key)
    wood, crown, both = (
        builder.images[keys[tile_name(t)]] for t in (log, leaf, leafy)
    )
    leaves = crown[..., 3:] > 0
    np.testing.assert_array_equal(both, np.where(leaves, crown, wood))


def test_cropping_a_region_keeps_its_middle() -> None:
    """A crop covers fewer pixels, at the same pixel size."""
    region = Region(0.0, 0.0, 0.5, 0.25, 32, 16)
    part = region.crop(16, 24)
    assert (part.width, part.height) == (16, 16)
    assert part.uv == pytest.approx((0.125, 0.0, 0.375, 0.25))
    assert region.crop(40, 40) is region


def test_atlas_regions_point_at_pixels() -> None:
    """Atlas regions address the right pixels and edges are extruded."""
    builder: AtlasBuilder[str] = AtlasBuilder(width=64)
    red = np.zeros((4, 6, 4), np.uint8)
    red[...] = (255, 0, 0, 255)
    builder.add("red", red)
    builder.add("blue", np.full((3, 3, 4), (0, 0, 255, 255), np.uint8))
    pixels, regions = builder.build()
    assert pixels.shape[0] == next_power_of_two(pixels.shape[0])
    r = regions["red"]
    x, y = round(r.u0 * 64), round(r.v0 * pixels.shape[0])
    assert (r.width, r.height) == (6, 4)
    assert (pixels[y : y + 4, x : x + 6] == red).all()
    # Edge pixels are extruded into the padding.
    assert tuple(pixels[y - 1, x]) == (255, 0, 0, 255)


TILE_SPACE = 34
"""A 32 px tile with its padding."""


def _crowded(
    count: int, width: int, max_size: int | None
) -> tuple[np.ndarray, dict[int, Region]]:
    """Pack `count` tiles of 32 px, each filled with its number.

    Returns:
        tuple[np.ndarray, dict[int, Region]]: The atlas and its regions.

    """
    builder: AtlasBuilder[int] = AtlasBuilder(width=width, max_size=max_size)
    for key in range(count):
        builder.add(key, np.full((32, 32, 4), key, np.uint8))
    return builder.build()


def _assert_tiles_found(
    pixels: np.ndarray, regions: dict[int, Region]
) -> None:
    """Check that every region of the atlas shows its own tile."""
    for key, region in regions.items():
        x = round(region.u0 * pixels.shape[1])
        y = round(region.v0 * pixels.shape[0])
        assert (pixels[y : y + 32, x : x + 32] == key).all()


def test_atlas_height_is_a_power_of_two_with_room() -> None:
    """With no limit, or room under it, the atlas is as tall as it was."""
    for limit in (None, 4096):
        pixels, regions = _crowded(9, 3 * TILE_SPACE, limit)
        assert pixels.shape == (128, 3 * TILE_SPACE, 4)
        _assert_tiles_found(pixels, regions)


def test_atlas_takes_the_height_it_uses_before_going_wider() -> None:
    """Too tall by a power of two, but fitting as it is: no padding up."""
    pixels, regions = _crowded(9, 3 * TILE_SPACE, 3 * TILE_SPACE + 8)
    assert pixels.shape == (3 * TILE_SPACE, 3 * TILE_SPACE, 4)
    _assert_tiles_found(pixels, regions)


def test_atlas_goes_wider_when_it_cannot_be_taller() -> None:
    """A small texture limit is met with a wider atlas, still all in it."""
    pixels, regions = _crowded(40, 3 * TILE_SPACE, 256)
    assert pixels.shape == (256, 6 * TILE_SPACE, 4)
    _assert_tiles_found(pixels, regions)


def test_atlas_that_cannot_fit_the_limit_says_so() -> None:
    """Images that need more than a limit-sized square are an error."""
    with pytest.raises(ValueError, match=r"do not fit in a 64px"):
        _crowded(40, 64, 64)


def test_an_image_wider_than_the_atlas_widens_it_up_to_the_limit() -> None:
    """A wide picture of a resource pack makes the atlas wider."""
    builder: AtlasBuilder[int] = AtlasBuilder(width=64, max_size=256)
    builder.add(0, np.full((8, 200, 4), 7, np.uint8))
    pixels, _ = builder.build()
    assert pixels.shape[1] == builder.max_size
    builder.max_size = 128
    with pytest.raises(ValueError, match=r"does not fit"):
        builder.build()


def test_colorkey() -> None:
    """The color key turns only matching pixels transparent."""
    pixels = np.array([[[255, 0, 254, 255], [1, 2, 3, 255]]], np.uint8)
    apply_colorkey(pixels, (255, 0, 254))
    assert pixels[0, 0, 3] == 0
    assert pixels[0, 1, 3] == OPAQUE


def test_anchored_text() -> None:
    """Text anchors resolve to the top left corner."""
    assert anchored((100, 100), (20, 10), Anchor.CENTER) == (90, 95)
    assert anchored((100, 100), (20, 10), Anchor.BOTTOM_RIGHT) == (80, 90)


def test_aligned_rect() -> None:
    """Bottom right alignment puts the rectangle left of the point."""
    rect = aligned_rect((100, 100), (20, 10), Align.BOTTOM_RIGHT)
    assert (rect.right, rect.bottom) == (100, 100)


def test_buttons(ui: Style) -> None:
    """Clicks hit the button they land on, and only that one."""
    buttons = [
        button_at("a", "A", (200, 100), ui),
        button_at("b", "B", (200, 164), ui),
    ]
    assert hit_button(buttons, (200, 100)) == "a"
    assert hit_button(buttons, (200, 164)) == "b"
    assert hit_button(buttons, (0, 0)) is None


def test_inventory_layout(ui: Style) -> None:
    """Slots are laid out in rows, and hit tests respect the hotbar mode."""
    columns, unit = 10, 3
    layout = InventoryLayout.create(columns, 50, ui, unit)
    first, below = layout.slot_rect(0), layout.slot_rect(columns)
    assert first.w == pytest.approx(SLOT_PIXELS * unit)
    assert below.x == first.x
    assert below.y == first.y + first.h + ui.slot.padding
    assert layout.slot_at(below.center, hotbar_only=False) == columns
    assert layout.slot_at(below.center, hotbar_only=True) is None
    # A click between two slots goes to the nearer one.
    second = layout.slot_rect(1)
    near_first = first.right + 1
    near_second = second.x - 1
    assert layout.slot_at((near_first, first.center[1]), hotbar_only=True) == 0
    assert (
        layout.slot_at((near_second, first.center[1]), hotbar_only=True) == 1
    )
    middle = (first.right + second.x) / 2
    assert layout.slot_at((middle, first.center[1]), hotbar_only=True) in {
        0,
        1,
    }
    hotbar = layout.bounds(hotbar_only=True)
    assert hotbar.contains_point(*layout.slot_rect(9).center)


def test_scrolled_inventory_layout(ui: Style) -> None:
    """A scrolling grid shows whole rows, moving the others out of reach."""
    columns, count, shown = 9, 54, 3
    full = InventoryLayout.create(columns, count, ui, 3)
    assert full.max_scroll == 0
    assert len(full.shown(hotbar_only=False)) == count
    layout = replace(full, rows_shown=shown)
    assert layout.rows == count // columns
    assert layout.max_scroll == layout.rows - shown
    assert layout.shown(hotbar_only=False) == range(shown * columns)
    scrolled = replace(layout, scroll=2)
    assert scrolled.shown(hotbar_only=False) == range(2 * columns, 5 * columns)
    # Slot 18 is on the top row now, where slot 0 was.
    assert scrolled.slot_rect(2 * columns) == layout.slot_rect(0)
    top = scrolled.slot_rect(2 * columns).center
    assert scrolled.slot_at(top, hotbar_only=False) == 2 * columns
    assert layout.slot_at(top, hotbar_only=False) == 0
    below = scrolled.slot_rect(5 * columns).center
    assert scrolled.slot_at(below, hotbar_only=False) is None
    bounds = scrolled.bounds(hotbar_only=False)
    assert bounds.h == layout.bounds(hotbar_only=False).h
    assert bounds.x == layout.bounds(hotbar_only=False).x


@pytest.mark.parametrize(
    ("clip", "ages", "frames"),
    [
        (
            AnimationClip(path="x", frame_ticks=5, loop=True),
            [0, 4, 5, 19, 20],
            [0, 0, 1, 3, 0],
        ),
        (
            AnimationClip(path="x", frame_ticks=5, loop=False),
            [0, 19, 20, 1000],
            [0, 3, 3, 3],
        ),
    ],
    ids=["loop", "once"],
)
def test_animation_frames(
    clip: AnimationClip, ages: list[int], frames: list[int]
) -> None:
    """Looping clips wrap around, others stop on their last frame."""
    assert [clip.frame_index(age, 4) for age in ages] == frames


MIN_COLORS = 6
"""A real character has hair, skin, clothes and an outline."""


def test_player_frames_are_real_sprites() -> None:
    """Player frames are real art that fits around the hitbox.

    Every animation has frames of one size, with transparency and several
    colors, and no part of the character is cut off by the frame's edges.
    The upright animations share one size at least as big as the hitbox;
    lying ones (swimming) are drawn around the hitbox's middle instead.
    """
    animations = load_animations(path.DATA_DIR)
    width, height = load_model(
        GameConfig, path.DATA_DIR / "game.json"
    ).player.size
    sizes = set()
    for clip in animations.mobs["player"].values():
        files = frame_files(path.TEXTURES_DIR / clip.path)
        assert files, clip.path
        clip_sizes = set()
        for file in files:
            pixels = load_rgba(file)
            clip_sizes.add(pixels.shape[:2])
            alpha = pixels[..., 3]
            assert (alpha == 0).any(), file  # Not a filled box.
            # Nothing touches the top or the sides, or the outline would be
            # cut off there. Feet stand on the bottom row.
            assert not alpha[0].any(), file
            assert not alpha[:, 0].any(), file
            assert not alpha[:, -1].any(), file
            opaque = pixels[alpha > 0][:, :3]
            assert len({tuple(c) for c in opaque.tolist()}) >= MIN_COLORS
        assert len(clip_sizes) == 1, clip.path
        ((clip_height, clip_width),) = clip_sizes
        if clip_height >= clip_width:
            sizes |= clip_sizes
    assert len(sizes) == 1
    ((frame_height, frame_width),) = sizes
    assert frame_width >= width
    assert frame_height >= height


def test_item_tooltips(content: Content) -> None:
    """Tooltips name the item, describe it and list what it does."""
    shovel = item_tooltip(ItemStack(content.items["iron_shovel"]), 60)
    assert shovel[0] == TooltipLine("Iron Shovel", LineKind.TITLE)
    texts = [line.text for line in shovel]
    assert content.items["iron_shovel"].spec.description in texts
    assert "Shovel power 50" in texts
    assert any(text.startswith("Swings in") for text in texts)

    dirt = item_tooltip(ItemStack(content.items["dirt_block"], 5), 60)
    assert dirt[0].text == "Dirt Block (x5)"
    assert "Stacks up to 64" in [line.text for line in dirt]


def test_tooltip_stays_on_screen() -> None:
    """Near the right and bottom edges the tooltip flips to the other side."""
    screen, mouse = (800, 600), (10.0, 10.0)
    assert tooltip_rect((100, 50), mouse, screen).x > mouse[0]
    flipped = tooltip_rect((100, 50), (790, 590), screen)
    assert flipped.right <= screen[0]
    assert flipped.bottom <= screen[1]


def test_grid_layout_scrolls_by_rows() -> None:
    """Only whole rows show, and any cell can be scrolled into view."""
    grid = GridLayout(
        count=10, columns=4, visible_rows=2, origin=(100, 50), cell=40, gap=4
    )
    assert (grid.rows, grid.max_scroll) == (3, 1)
    assert grid.visible(0) == range(8)
    assert grid.visible(1) == range(4, 10)
    assert grid.clamp_scroll(-3) == 0
    assert grid.clamp_scroll(9) == 1
    assert grid.scroll_to(9, 0) == 1
    assert grid.scroll_to(5, 0) == 0
    assert grid.scroll_to(0, 1) == 0
    assert grid.cell_at((101, 51), 0) == 0
    assert grid.cell_at((101, 51), 1) == grid.columns
    assert grid.cell_at((141, 51), 0) == 0  # the gap: the nearer cell
    assert grid.cell_at((143, 51), 0) == 1
    assert grid.cell_at((101, 139), 0) is None  # a hidden row
    assert grid.cell_at((101 + 2 * 44, 95), 1) is None  # past the last cell
    assert (grid.area.w, grid.area.h) == (172, 84)


def test_tooltips_show_damage_defense_and_ammo(content: Content) -> None:
    """Swords, armor and bows say what they do."""

    def stats(name: str) -> list[str]:
        lines = item_tooltip(ItemStack(content.items[name]), 60)
        return [line.text for line in lines if line.kind is LineKind.STAT]

    assert "Damage 8" in stats("iron_sword")
    assert "Defense 3" in stats("iron_chestplate")
    pick = content.items["iron_pickaxe"]
    worn = item_tooltip(ItemStack(pick, 1, 10), 60)
    assert f"Durability {(pick.spec.uses or 0) - 10}/{pick.spec.uses}" in [
        line.text for line in worn
    ]
    assert any(text.startswith("Shoots arrows") for text in stats("bow"))
    assert any(text.startswith("Shoots gravel for") for text in stats("sling"))


def test_smart_cursor_aims_at_the_first_block_towards_the_mouse(
    content: Content,
) -> None:
    """The ray from the player picks the closest solid tile on its way."""
    from sch5n.client.aim import smart_target  # ruff: ignore[import-outside-top-level]
    from sch5n.world.tilemap import TileMap  # ruff: ignore[import-outside-top-level]

    tiles = TileMap(content.blocks)
    dirt = content.blocks.id_of("dirt")
    for x in (3, 4, 5):
        tiles.set(x, 0, dirt)
    player = Player(GameConfig(), Inventory(10), (0.0, 4.5), GameMode.SURVIVAL)
    eye = player.eye
    assert smart_target(tiles, player, (eye[0] + 400.0, eye[1]), 32) == (3, 0)
    assert smart_target(tiles, player, (eye[0] - 400.0, eye[1]), 32) is None
    assert smart_target(tiles, player, eye, 32) is None
    tiles.set(3, 0, 0)
    tiles.set(8, 0, dirt)
    assert smart_target(tiles, player, (eye[0] + 400.0, eye[1]), 32) == (4, 0)
    tiles.set(4, 0, 0)
    tiles.set(5, 0, 0)
    assert smart_target(tiles, player, (eye[0] + 400.0, eye[1]), 32) is None


def test_snapshots_carry_the_mood_and_age_of_creatures() -> None:
    """A client rebuilds love, taming, sitting and babyhood from a snapshot."""
    from sch5n.net.client import ClientWorld  # ruff: ignore[import-outside-top-level]
    from sch5n.net.protocol import MobState  # ruff: ignore[import-outside-top-level]

    state = MobState(
        kind="wolf",
        x=10.0,
        y=20.0,
        tamed=True,
        sitting=True,
        baby=True,
        love=True,
    )
    mob = ClientWorld._mob(state)  # ruff: ignore[private-member-access]
    assert mob.tamed
    assert mob.sitting
    assert mob.baby
    assert mob.love
    plain = ClientWorld._mob(MobState(kind="wolf", x=0.0, y=0.0))  # ruff: ignore[private-member-access]
    assert not (plain.tamed)
    assert not (plain.sitting)
    assert not (plain.baby)
    assert not (plain.love)


def test_world_clicks_go_through_an_open_inventory() -> None:
    """Outside the panel a click places and breaks; over it, it does not."""
    from sch5n.client.inventory_mouse import acts_on_world  # ruff: ignore[import-outside-top-level]

    tile = (3, 4)
    assert acts_on_world(inventory_open=False, target=tile, dragging=False)
    assert acts_on_world(inventory_open=False, target=None, dragging=False)
    assert acts_on_world(inventory_open=True, target=tile, dragging=False)
    assert not acts_on_world(inventory_open=True, target=None, dragging=False)
    assert not acts_on_world(inventory_open=True, target=tile, dragging=True)


def test_a_worn_tool_shows_a_shrinking_coloured_bar() -> None:
    """New tools show no bar; worn ones go from green to red."""
    from sch5n.client.hud import wear_bar  # ruff: ignore[import-outside-top-level]

    assert wear_bar(100, 0) is None
    assert wear_bar(None, 5) is None
    fresh, green = wear_bar(100, 10) or (0, (0, 0, 0))
    worn, red = wear_bar(100, 95) or (1, (0, 0, 0))
    assert fresh > worn
    assert green != red
    assert wear_bar(100, 150) == (0.0, red)


def test_button_rows_wrap_when_too_wide() -> None:
    """Buttons that do not fit one row go on the next, keeping their order."""
    assert button_rows([100, 100, 100], 400, 10) == [[0, 1, 2]]
    assert button_rows([100, 100, 100], 250, 10) == [[0, 1], [2]]
    assert button_rows([300, 100], 250, 10) == [[0], [1]]
    assert button_rows([], 250, 10) == [[]]


def test_camera_looks_ahead_of_a_runner_and_back_when_it_stops() -> None:
    """The view leads in the running direction, then eases back."""
    cam = Camera()
    for _ in range(300):
        cam.track((0, 0), 2.0, 0.05)
    assert cam.lead_x == pytest.approx(2.0 * LOOK_AHEAD_TICKS, rel=0.05)
    assert cam.center_x > 0
    for _ in range(600):
        cam.track((0, 0), 0.0, 0.05)
    assert abs(cam.lead_x) < 1
    assert abs(cam.center_x) < 1


def test_camera_lead_is_capped() -> None:
    """A fast body does not drag the view further than the cap."""
    cam = Camera()
    for _ in range(600):
        cam.track((0, 0), 50.0, 0.05)
    assert cam.lead_x == pytest.approx(MAX_LEAD, rel=0.01)


def test_camera_ignores_small_vertical_moves() -> None:
    """A one block step or a hop inside the dead zone leaves the view still."""
    cam = Camera()
    for height in (0, DEAD_ZONE_Y / 2, -DEAD_ZONE_Y / 2, 0):
        for _ in range(50):
            cam.track((0, height), 0.0, 0.1)
    assert cam.center_y == pytest.approx(0)
    for _ in range(500):
        cam.track((0, 400), 0.0, 0.1)
    assert cam.center_y == pytest.approx(400 - DEAD_ZONE_Y, abs=0.5)


def test_camera_shake_fades_and_stops() -> None:
    """A kick moves the picture a little and then settles at rest."""
    cam = Camera()
    screen = (200, 100)
    rest = cam.offset(screen)
    cam.kick(4.0)
    assert cam.shake != (0.0, 0.0)
    for _ in range(SHAKE_TICKS):
        cam.settle()
    assert cam.shake == (0.0, 0.0)
    assert cam.offset(screen) == rest


@pytest.mark.parametrize("zoom", [1.0, 2.0])
@pytest.mark.parametrize("speed", [1.6, 2.4, 3.7])
def test_a_runner_holds_still_on_the_screen_while_the_camera_follows(
    zoom: float, speed: float
) -> None:
    """Sprite and camera both snap to pixels, so they must snap together.

    The sprite is drawn on the whole pixel nearest the body's middle; at a
    steady speed it must then keep one screen place instead of shaking by
    a pixel to and fro against the background.
    """
    screen = (1280.0, 720.0)
    cam = Camera((0.0, 0.0), zoom)
    x = 0.0
    places = []
    for tick in range(900):
        x += speed
        cam.track((x, 0.0), speed, 2.0 / 60)
        left = round(x) - 7
        places.append((left - cam.offset(screen)[0]) * zoom)
        del tick
    settled = places[-300:]
    assert max(settled) - min(settled) == 0


@pytest.mark.parametrize("zoom", [0.5, 1.0, 2.0, 4.0])
def test_a_body_falling_at_full_speed_stays_on_the_screen(zoom: float) -> None:
    """The slow follow alone lagged 300 pixels behind a body at 10 a tick."""
    screen = (1280.0, 720.0)
    cam = Camera((0.0, 0.0), zoom)
    fall, drop = 10.0, 0.0
    for _ in range(400):
        drop += fall
        cam.track((0.0, drop), 0.0, 2.0 / 60, screen)
        shown = (drop - cam.top_left(screen)[1]) * zoom
        assert 0 <= shown <= screen[1]
    # Stopped, it settles back to the usual place.
    for _ in range(600):
        cam.track((0.0, drop), 0.0, 2.0 / 60, screen)
    assert cam.center_y == pytest.approx(drop - DEAD_ZONE_Y, abs=1)


def test_a_quake_fades_with_distance_and_a_stronger_shake_is_kept() -> None:
    """Close to a boss it is felt, far off it is not; the settings scale it."""
    tile = 16
    assert quake(1.0, 0.0, tile) > quake(1.0, 5 * tile, tile) > 0
    assert quake(1.0, 40 * tile, tile) == 0
    assert quake(0.6, 0.0, tile) < quake(1.0, 0.0, tile)
    assert SHAKE_SCALE[ShakeLevel.OFF] == 0
    assert SHAKE_SCALE[ShakeLevel.LOW] < SHAKE_SCALE[ShakeLevel.HIGH]
    strong, weak = 3.0, 1.0
    cam = Camera()
    cam.kick(strong)
    cam.kick(weak)
    assert max(abs(v) for v in cam.shake) > weak
    cam.kick(0.0)
    assert max(abs(v) for v in cam.shake) > weak
    cam.kick(strong + 1)
    assert max(abs(v) for v in cam.shake) > strong


@pytest.mark.parametrize("zoom", [0.5, 1.0, 1.5, 2.5, 4.0])
@pytest.mark.parametrize("shake", [0.0, 3.0])
def test_the_picture_never_shows_below_the_end_of_the_world(
    zoom: float, shake: float
) -> None:
    """A camera on the hard floor stops there instead of showing the dark."""
    screen = (1280.0, 720.0)
    bottom = 3072.0
    cam = Camera((0.0, bottom + 500), zoom)
    cam.bottom = bottom
    cam.kick(shake)
    for fraction in (0.0, 0.3, 0.7):
        cam.center_y = bottom - 40 + fraction
        assert cam.view(screen).bottom <= bottom
        assert cam.offset(screen)[1] + screen[1] / zoom <= bottom
        cam.settle()
    # Well above it nothing changes.
    cam.center_y = bottom - 2000
    assert cam.top_left(screen)[1] == pytest.approx(
        cam.center_y - screen[1] / zoom / 2
    )


MIN_GLIDE_STEPS = 5


def test_a_zoom_glides_to_its_step_and_lands_on_it_exactly() -> None:
    """Between steps the zoom is in between; at rest it is the step itself."""
    cam = Camera((0.0, 0.0), 1.0)
    cam.zoom_to(3.0)
    seen = []
    for _ in range(60):
        cam.ease_zoom()
        seen.append(cam.zoom)
    assert seen[0] > 1.0
    assert seen == sorted(seen)
    assert len({round(z, 6) for z in seen}) > MIN_GLIDE_STEPS
    assert cam.zoom == pytest.approx(3.0)
    assert cam.zoom_goal == pytest.approx(3.0)
    cam.zoom_to(0.5)
    for _ in range(60):
        cam.ease_zoom()
    assert cam.zoom == pytest.approx(0.5)
    # Setting the zoom outright cancels a glide.
    cam.zoom_to(2.0)
    cam.zoom = 1.0
    cam.ease_zoom()
    assert cam.zoom == pytest.approx(1.0)
