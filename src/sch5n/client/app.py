# Copyright (c) 2026 Schunche
"""The client application: window, GL context, main loop and scenes."""

from __future__ import annotations

import signal
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING
lazy from pathlib import Path

import moderngl
from pydantic import ValidationError

from sch5n.client import keys
from sch5n.client.assets import ClientAssets
from sch5n.client.audio import Audio
from sch5n.client.hud_layout import effective_pixel, factor, fitting_pixels
from sch5n.client.keybinds import Keybinds
from sch5n.client.render.atlas import create_texture
from sch5n.client.render.background import BackgroundRenderer
from sch5n.client.render.batch import SpriteBatch, rgba
from sch5n.client.render.gles import create_gles_context
from sch5n.client.render.scenery import SceneryRenderer
from sch5n.client.render.sky import SkyRenderer
from sch5n.client.render.text import (
    Anchor,
    TextRenderer,
    TextStyle,
    system_font,
)
from sch5n.client.resourcepacks import ResourceStack, open_stack, pack_name
from sch5n.client.soft_keyboard import SoftKeyboard
from sch5n.client.steam import Steam
from sch5n.client.style import Style
from sch5n.client.textures import TextureSource
from sch5n.client.touch import TouchScreen
from sch5n.client.trophies import FILE_NAME as TROPHIES_FILE
from sch5n.client.trophies import Trophies
from sch5n.client.ui import set_press
from sch5n.client.ui_sound import UiSounds
from sch5n.client.video import apply_display
from sch5n.client.window import (
    AppLowMemoryEvent,
    AppPauseEvent,
    AppResumeEvent,
    AppTerminateEvent,
    FocusEvent,
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ResizeEvent,
    Window,
)
from sch5n.game.config import (
    BackgroundKind,
    CursorStyle,
    DisplayMode,
    GameMode,
    Rgba,
    Settings,
    gui_pixel,
)
from sch5n.game.content import (
    Content,
    load_animations,
    load_settings,
    load_ui,
    save_settings,
)
from sch5n.i18n import (
    DEFAULT_LANGUAGE,
    set_language,
    set_touch,
    tr,
    translate_line,
)
from sch5n.log.logger import LOGGER
from sch5n.net.connection import finish_closing
from sch5n.utility import path
from sch5n.world.save import user_worlds_dir
lazy from sch5n.client.scenes.multiplayer import follow_steam

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.client.scenes.base import Scene
    from sch5n.client.window import Event

MAX_TICKS_PER_FRAME = 5
"""Ticks are dropped beyond this, so a slow frame does not snowball."""
UNFOCUSED_FPS = 30
"""Frames a second drawn while the window is open but another one has the
focus: nobody is playing, and the game need not race a game of its own."""
SCREEN_SHARE = 0.95
"""Share of the screen a window that was too big for it is given, leaving
room for its title bar and the taskbar."""
WINDOW_ICON_SIZE = 64
BUSY_TEXT_SIZE = 24
"""Font size, at the 100% GUI scale, of the line `App.show_busy` draws."""


def _display(settings: Settings) -> tuple[object, ...]:
    """Pick out what decides how the window covers the screen.

    Returns:
        tuple[object, ...]: Equal for settings that look the same. The
        resolution only counts in exclusive fullscreen.

    """
    if settings.display_mode is not DisplayMode.EXCLUSIVE:
        return (settings.display_mode,)
    return (
        settings.display_mode,
        settings.fullscreen_width,
        settings.fullscreen_height,
        settings.fullscreen_refresh,
    )


@dataclass(frozen=True, slots=True)
class Options:
    """Command line options of the client."""

    map_path: Path | None = None
    """Map to play or edit. `None` plays the default map."""
    game_mode: GameMode = GameMode.SURVIVAL
    seed: int | None = None
    max_frames: int | None = None
    """Stop after this many frames. For automated runs."""
    hidden: bool = False
    """Do not show the window. For automated runs."""
    connect: str | None = None
    """Join the server at this address right away."""
    steam_lobby: int | None = None
    """Join this Steam lobby right away, like when Steam starts the game
    for an invite."""
    settings_file: Path | None = None
    """Where user settings are read and saved. Defaults to the per-user
    config directory."""
    worlds_dir: Path | None = None
    """Where worlds are saved. Defaults to the per-user data directory."""
    resource_packs_dir: Path | None = None
    """Where resource packs are kept. Defaults to the per-user data
    directory."""
    touch: bool = False
    """Show the touch controls, with the mouse as a finger, to try them on
    a desktop. Android always shows them."""


def _reason(error: Exception) -> str:
    """Say in a line why a pack could not be loaded.

    Returns:
        str: The first thing wrong, as short as it can be said.

    """
    if isinstance(error, ValidationError) and error.errors():
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        return f"{error.title}: {where}: {first["msg"]}"[:120]
    lines = str(error).strip().splitlines()
    return (lines[0] if lines else type(error).__name__)[:120]


class App:  # ruff: ignore[too-many-public-methods]
    """Runs one scene at a time at a fixed tick rate."""

    def __init__(self, options: Options | None = None) -> None:
        """Load data, open the window and build GPU resources."""
        self.options = options or Options()
        self.content = Content.load(path.DATA_DIR)
        self.settings_file = (
            self.options.settings_file or path.user_settings_file()
        )
        self.notices: list[str] = []
        """Problems found while starting or running that the player should
        hear of, as English lines; the main menu shows them."""
        self.settings = load_settings(
            path.DATA_DIR, self.settings_file, self.notices
        )
        self._settings_unsaved = False
        set_language(self.settings.language or DEFAULT_LANGUAGE)
        self.steam = Steam.start(
            enabled=self.settings.steam and not self.options.hidden
        )
        self._use_steam_name()
        self.trophies = self._load_trophies()
        if self.options.steam_lobby is not None:
            self.steam.request_join(self.options.steam_lobby)
        self.worlds_dir = self.options.worlds_dir or user_worlds_dir()
        self.keybinds = Keybinds(self.settings.keybinds)
        self.ui = Style(load_ui(path.DATA_DIR), self.settings.theme)
        self.touch = TouchScreen.create(
            self.ui.config.touch, requested=self.options.touch
        )
        # Texts say tap instead of click, with no mouse to click with.
        set_touch(on=self.touch.enabled)
        self.animations = load_animations(path.DATA_DIR)
        self.packs_dir = (
            self.options.resource_packs_dir or path.resource_packs_dir()
        )
        self.resources = open_stack(
            path.ASSETS_DIR, self.packs_dir, self.settings.resource_packs
        )
        self.resource_notice = ""
        """What went wrong with the packs the last time they were loaded."""
        self.audio = Audio(
            enabled=not self.options.hidden, resources=self.resources
        )

        self._open_window()
        self._build_renderers()
        # Reading the textures takes about a second: say so, not a blank
        # window.
        self._update_viewport()
        self.show_busy(tr("Loading the game"))
        self.assets = self._first_assets()
        if not self.resource_notice:
            self.resource_notice = self.pack_faults()
        self.window.set_icon(
            self.assets.load_image(
                self.animations.window_icon,
                (WINDOW_ICON_SIZE, WINDOW_ICON_SIZE),
            )
        )
        self._apply_cursor(None)
        self._restore_position()
        self._fit_to_screen()
        self._apply_video(None)
        self._init_state()
        self._update_viewport()

    def _init_state(self) -> None:
        """Set the run state that needs the window and the assets."""
        self._textures: dict[str, moderngl.Texture] = {}
        self._exit_callbacks: list[Callable[[], None]] = []
        self._signal_handlers: dict[int, object] = {}
        """What the terminate and hang-up signals did before the loop."""
        self._pause_callbacks: list[Callable[[], None]] = []
        self.ui_sounds = UiSounds(self.audio)
        """Ticks and clicks of the menu buttons."""
        self.keyboard = SoftKeyboard(self.window)
        """Turns text input, and so Android's keyboard, on for fields."""
        self.paused = False
        """In the background (Android): nothing is drawn, the sound holds
        and a single player game waits, as behind the settings."""
        self._unsaved = False
        """The window was dragged to a size, or a slider is being dragged,
        and the settings are not saved yet; closing saves them."""
        self.unfocused = False
        """Another window has the focus, after this one had it. A window that
        never reported having it is not counted: it may simply not say."""

        self.screen: tuple[int, int] = self.window.size
        self.scene: Scene | None = None
        self.close_guard: Callable[[], bool] | None = None
        """Asked before the window closes; False keeps it open."""
        self._next_scene: Scene | None = None
        self.frame = 0
        self.fps = 0.0
        self.frame_draw_calls = 0
        """Draw calls of the last whole frame, for the F3 lines: the count of
        the frame being drawn is partial while its overlay is made."""
        self.tick_alpha = 1.0
        """How far, from 0 to 1, the frame being drawn is from the last tick
        to the next one."""

    def _open_window(self) -> None:
        """Open the window and its OpenGL context."""
        self.window = Window(
            self.content.game.title,
            (self.settings.window_width, self.settings.window_height),
            vsync=self.settings.vsync,
            visible=not self.options.hidden,
        )
        self.ctx = (
            create_gles_context()
            if self.window.is_gles
            else moderngl.create_context()
        )
        self.ctx.enable(moderngl.BLEND)
        self.ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
        LOGGER.info("OpenGL renderer: %s", self.ctx.info["GL_RENDERER"])

    def _build_renderers(self) -> None:
        """Create the sprite batch and the world renderers."""
        self.batch = SpriteBatch(self.ctx, path.SHADER_DIR)
        self.background = BackgroundRenderer(self.ctx, path.SHADER_DIR)
        self.sky = SkyRenderer(self.ctx, path.SHADER_DIR)
        self.scenery = SceneryRenderer(self.ctx, path.SHADER_DIR)
        self.text = self._text_renderer()

    @property
    def tick_rate(self) -> int:
        """Game ticks per second."""
        return self.content.game.tick_rate

    def texture(
        self, image: str, size: tuple[int, int] | None = None
    ) -> moderngl.Texture:
        """Load a standalone texture (not in the atlas) once.

        Returns:
            moderngl.Texture: The texture.

        """
        key = f"{image}@{size}"
        texture = self._textures.get(key)
        if texture is None:
            # A picture asked for at other sizes (as the window is resized)
            # is only wanted at the last one.
            for other in [
                k for k in self._textures if k.startswith(f"{image}@")
            ]:
                self._textures.pop(other).release()
            texture = self._textures[key] = create_texture(
                self.ctx, self.assets.load_image(image, size)
            )
        return texture

    def show_busy(self, text: str) -> None:
        """Show a frame that says `text`, ahead of work that holds the loop up.

        The loop draws nothing while the work runs, so the window would be
        blank (before the first frame) or stuck on the last one. Needs only
        the renderers, no textures.
        """
        if self._window_is_flat():
            return
        style = self.ui
        self.clear(style.theme.colors.background)
        self.batch.begin(self.window.size)
        width, height = self.window.size
        self.text.draw(
            self.batch,
            text,
            (width / 2, height / 2),
            TextStyle(
                style.font(BUSY_TEXT_SIZE),
                rgba(style.color("text")),
                Anchor.CENTER,
            ),
        )
        self.batch.flush()
        self.window.swap()

    def _new_assets(self, stack: ResourceStack) -> ClientAssets:
        return ClientAssets(
            self.ctx, TextureSource(stack), self.content, self.animations
        )

    def _first_assets(self) -> ClientAssets:
        """Load the textures of the resource packs in the settings.

        Returns:
            ClientAssets: The textures. Packs that cannot be used are left
            out, and the game's own are used if none can.

        """
        try:
            return self._new_assets(self.resources)
        except Exception as error:  # ruff: ignore[blind-except]
            LOGGER.warning("Resource packs failed: %s", error)
        self._drop_broken(self.settings.resource_packs)
        return self._new_assets(self.resources)

    def _load_error(self, pack_ids: list[str]) -> str | None:
        """Try the packs out on a texture atlas made and thrown away.

        Returns:
            str | None: Why they cannot be used, `None` when they can.

        """
        stack = open_stack(path.ASSETS_DIR, self.packs_dir, pack_ids)
        try:
            self._new_assets(stack).release()
        except Exception as error:  # ruff: ignore[blind-except]
            LOGGER.warning("Resource packs %s failed: %s", pack_ids, error)
            return _reason(error)
        finally:
            stack.close()
        return None

    def _drop_broken(self, pack_ids: list[str]) -> list[str]:
        """Keep only the packs that load, in the order given.

        The settings and the stack in use are changed to match, and
        `resource_notice` says who was left out and why.

        Returns:
            list[str]: The packs that were left out.

        """
        reasons = {i: self._load_error([i]) for i in pack_ids}
        good = [i for i in pack_ids if reasons[i] is None]
        together = self._load_error(good) if good else None
        if together is not None:
            good = []
            reasons = dict.fromkeys(pack_ids, together)
        failed = [i for i in pack_ids if i not in good]
        self.resources.close()
        self.resources = open_stack(path.ASSETS_DIR, self.packs_dir, good)
        self.settings = self.settings.model_copy(
            update={"resource_packs": good}
        )
        names = [pack_name(self.packs_dir, pack_id) for pack_id in failed]
        if len(failed) == 1 and reasons[failed[0]]:
            self.resource_notice = tr(
                "Could not use {name}: {reason}",
                name=names[0],
                reason=reasons[failed[0]],
            )
        else:
            self.resource_notice = tr(
                "Could not use: {names}", names=", ".join(names)
            )
        return failed

    def pack_faults(self) -> str:
        """Say which files of the packs in use could not be used.

        Returns:
            str: The first such file, with its pack and why, and how many
            more there are; empty when every file was fine.

        """
        faults = self.resources.faults
        if not faults:
            return ""
        (pack_id, file), reason = next(iter(faults.items()))
        name = pack_name(self.packs_dir, pack_id)
        file = file.removeprefix("textures/")
        if len(faults) == 1:
            return tr(
                "{pack}: {file} cannot be used ({reason}); "
                "the game's own is used",
                pack=name,
                file=file,
                reason=translate_line(reason),
            )
        return tr(
            "{pack}: {file} and {count} more cannot be used ({reason}); "
            "the game's own are used",
            pack=name,
            file=file,
            count=len(faults) - 1,
            reason=translate_line(reason),
        )

    def reload_resources(self) -> list[str]:
        """Use the packs the settings list, for pictures and sounds.

        Returns:
            list[str]: Packs that could not be loaded and were turned off.

        """
        self.show_busy(tr("Reloading the resource packs"))
        ids = self.settings.resource_packs
        self.resource_notice = ""
        previous = self.resources
        self.resources = open_stack(path.ASSETS_DIR, self.packs_dir, ids)
        failed: list[str] = []
        try:
            self.assets.reload(TextureSource(self.resources))
        except Exception as error:  # ruff: ignore[blind-except]
            LOGGER.warning("Resource packs failed: %s", error)
            self.resources.close()
            self.resources = previous
            failed = self._drop_broken(ids)
            self.assets.reload(TextureSource(self.resources))
        else:
            previous.close()
        for texture in self._textures.values():
            texture.release()
        self._textures.clear()
        self._apply_cursor(None)
        self.window.set_icon(
            self.assets.load_image(
                self.animations.window_icon,
                (WINDOW_ICON_SIZE, WINDOW_ICON_SIZE),
            )
        )
        self.audio.use_resources(self.resources)
        self.text.take_over(self._text_renderer())
        if not failed:
            self.resource_notice = self.pack_faults()
        return failed

    def _load_trophies(self) -> Trophies:
        """Load the player's achievements and make sure Steam has them.

        Returns:
            Trophies: Every achievement earned, in any world.

        """
        trophies = Trophies(self.settings_file.with_name(TROPHIES_FILE))
        self.steam.unlock_achievements(sorted(trophies.earned))
        return trophies

    def _use_steam_name(self) -> None:
        """Take the Steam name as the player name, with Steam signed in.

        It cannot be changed in the game then (`steam_name`); a name
        changed in Steam is picked up on the next start.
        """
        self.steam_name = self.steam.player_name()
        """The player's Steam name, which is their name in the game, or
        `None` without Steam."""
        if self.steam_name and self.settings.player_name != self.steam_name:
            self.settings = self.settings.model_copy(
                update={"player_name": self.steam_name}
            )

    def update_settings(self, *, save: bool = True, **changes: object) -> None:
        """Change settings, apply them to the window and save them.

        The current keybinds are always included. With Steam signed in the
        player name stays the Steam name. A change that comes many times a
        second, like a slider being dragged, passes `save=False` to leave
        the disk (which waits for it to be written) alone, and has the
        settings saved when it ends, with `update_settings()`, or else on
        closing.
        """
        previous = self.settings
        if self.steam_name:
            changes["player_name"] = self.steam_name
        mode = changes.get("display_mode")
        if isinstance(mode, DisplayMode) and mode.fullscreen:
            changes.setdefault("fullscreen_kind", mode)
        self.settings = Settings.model_validate({
            **previous.model_dump(),
            **changes,
            "keybinds": self.keybinds.to_config(),
        })
        self._apply_video(previous)
        self.ui.set_theme(self.settings.theme)
        if previous.language != self.settings.language:
            set_language(self.settings.language or DEFAULT_LANGUAGE)
        self._apply_cursor(previous)
        self.audio.follow(self.settings)
        if previous.gui_scale != self.settings.gui_scale:
            self._update_viewport()
        if previous.resource_packs != self.settings.resource_packs:
            self.reload_resources()
        if previous.font != self.settings.font:
            self.text.take_over(self._text_renderer())
        if save:
            self._save_settings()
        else:
            self._unsaved = True

    def _save_settings(self) -> None:
        """Write the settings; tell the player once if that does not work."""
        self._unsaved = False
        if save_settings(self.settings, self.settings_file):
            self._settings_unsaved = False
            LOGGER.info("Saved settings to %s", self.settings_file)
        elif not self._settings_unsaved:
            self._settings_unsaved = True
            self.notices.append(
                f"Could not save the settings to {self.settings_file.name}: "
                "they are lost when the game closes. Check the free disk "
                "space and that its folder can be written to."
            )

    def take_notices(self) -> str:
        """Hand over the problems to show, once.

        Returns:
            str: The lines joined with spaces, empty if there are none.

        """
        text = " ".join(map(translate_line, self.notices))
        self.notices.clear()
        return text

    def _apply_video(self, previous: Settings | None) -> None:
        s = self.settings
        size = (s.window_width, s.window_height)
        if previous is not None and (
            (previous.window_width, previous.window_height) != size
        ):
            self.window.set_size(size)
        if previous is None or _display(previous) != _display(s):
            apply_display(self.window.display, s)
        if previous is None or previous.vsync != s.vsync:
            Window.set_vsync(vsync=s.vsync)

    def toggle_fullscreen(self) -> None:
        """Switch between the window and the last fullscreen mode chosen."""
        s = self.settings
        self.update_settings(
            display_mode=(
                DisplayMode.WINDOWED
                if s.display_mode.fullscreen
                else s.fullscreen_kind
            )
        )

    def switch(self, scene: Scene) -> None:
        """Make `scene` active at the end of the current frame."""
        self._next_scene = scene

    def quit(self) -> None:
        """Stop the main loop after the current frame."""
        self.window.close()

    def end_now(self) -> None:
        """Close the window whatever the close guard says.

        For the system ending the app: nothing may ask a question then, and
        the exit callbacks save on the way out.
        """
        self.close_guard = None
        self.window.close()

    def _end_on_signal(self) -> dict[int, object]:
        """Have a terminate or hang-up signal close the game like its window.

        Logging out or shutting down sends one; the default would end the
        process on the spot, with the hosted world not saved since the last
        autosave. Does nothing where the signal does not exist or the loop
        is not on the main thread.

        Returns:
            dict[int, object]: The handlers that were replaced, to give back.

        """
        previous: dict[int, object] = {}
        for name in ("SIGTERM", "SIGHUP"):
            number = getattr(signal, name, None)
            if number is None:
                continue
            try:
                previous[number] = signal.signal(
                    number, lambda *_: self.end_now()
                )
            except ValueError:  # not the main thread
                break
        return previous

    def close_confirmed(self) -> bool:
        """Whether to stop now: closing was asked for and nothing objects.

        Returns:
            bool: True to leave the main loop.

        """
        if not self.window.should_close:
            return False
        if self.close_guard is None or self.close_guard():
            return True
        self.window.close(requested=False)
        return False

    def _window_is_flat(self) -> bool:
        """Whether the window has no area, as a minimized one can.

        Returns:
            bool: True if its width or height, or the frame buffer's, is 0.

        """
        return min(*self.window.size, *self.window.framebuffer_size) <= 0

    def _update_viewport(self) -> None:
        self.screen = self.window.size
        fb_w, fb_h = self.window.framebuffer_size
        self.ctx.viewport = (0, 0, fb_w, fb_h)
        self.batch.ui_pixel = self.gui_pixel()
        self.ui.scale = factor(self.batch.ui_pixel)

    def gui_pixel(self) -> int:
        """Size the UI pixel for the GUI scale and the window.

        Returns:
            int: Screen pixels per UI pixel: what the scale asks for, or
            for the window height when it is automatic, and never more than
            the window has room for.

        """
        scale = self.settings.gui_scale
        return effective_pixel(
            None if scale is None else gui_pixel(scale),
            self.screen,
            self._inventory_shape,
            self.ui,
        )

    def gui_pixels(self) -> list[int]:
        """List the UI pixel sizes this window has room for.

        Returns:
            list[int]: Screen pixels per UI pixel, smallest first.

        """
        return fitting_pixels(self.screen, self._inventory_shape, self.ui)

    @property
    def _inventory_shape(self) -> tuple[int, int]:
        inventory = self.content.game.inventory
        return inventory.columns, inventory.size

    @property
    def pending_scene(self) -> Scene | None:
        """Scene that becomes active at the end of the frame, if any."""
        return self._next_scene

    def _apply_scene_switch(self, current: Scene) -> Scene:
        """Activate the pending scene, if any.

        Returns:
            Scene: The active scene.

        """
        upcoming = self._next_scene
        if upcoming is None:
            return current
        self._next_scene = None
        current.on_exit()
        self.scene = upcoming
        LOGGER.debug("Scene: %s", type(upcoming).__name__)
        upcoming.on_enter()
        upcoming.update_layout()
        self.ui_sounds.arrive()
        return upcoming

    def _text_renderer(self) -> TextRenderer:
        """Render text in the chosen font.

        Returns:
            TextRenderer: A renderer for the font in the settings.

        """
        font = self.ui.config.fonts[self.ui.font_name(self.settings.font)]
        file: str | bytes | None
        if font.file is not None:
            name = f"fonts/{font.file}"
            packed = self.resources.origin(name)
            file = (
                self.resources.read(name)
                if packed
                else str(path.FONTS_DIR / font.file)
            )
        else:
            file = system_font(font.system)
        text = TextRenderer(
            self.ctx,
            file,
            pixel_grid=font.pixel_grid,
            scale_step=font.scale_step,
        )
        self.ui.font_step = text.scale_step if text.pixelated else 0
        return text

    @property
    def draws_cursor(self) -> bool:
        """Whether the game draws the cursor instead of the OS.

        The OS cursor cannot be tinted, so a colored game cursor is drawn.
        """
        settings = self.settings
        return (
            settings.cursor is CursorStyle.GAME
            and settings.cursor_color is not None
        )

    def _apply_cursor(self, previous: Settings | None) -> None:
        """Show the OS pointer, the game's cursor image, or hide the OS one.

        The game's image is shown by the OS so it never lags, unless it is
        colored: then `draw_cursor` draws it.
        """
        s = self.settings
        if (
            previous is not None
            and previous.cursor == s.cursor
            and previous.cursor_color == s.cursor_color
        ):
            return
        if s.cursor is CursorStyle.SYSTEM:
            self.window.cursor.use_system()
        elif s.cursor_color is None:
            self.window.cursor.set_image(
                self.assets.load_image(self.animations.cursor)
            )
        else:
            self.window.cursor.hide()

    def draw_cursor(self, pos: tuple[float, float] | None = None) -> None:
        """Draw the mouse cursor in screen space, if it is colored.

        An uncolored cursor is the OS cursor, which needs no drawing.
        `pos` defaults to the mouse position.
        """
        color = self.settings.cursor_color
        if color is None or not self.draws_cursor:
            return
        region = self.assets.cursor
        x, y = self.window.mouse_pos if pos is None else pos
        self.batch.sprite(
            self.assets.atlas,
            (round(x), round(y), region.width, region.height),
            region,
            rgba(color),
        )

    def draw_background(self) -> None:
        """Fill the screen with the theme's menu background.

        Call before `batch.begin`; it starts a screen space batch itself.
        """
        theme = self.ui.theme
        self.clear(theme.colors.background)
        self.batch.begin(self.screen)
        match theme.background.kind:
            case BackgroundKind.SHADER:
                self.batch.flush()
                self.background.draw(theme.background, Window.time())
            case BackgroundKind.IMAGE if theme.background.image:
                texture = self.texture(theme.background.image)
                self.batch.sprite(texture, (0, 0, *self.screen))
            case _:
                pass

    def clear(self, color: Rgba) -> None:
        """Clear the screen."""
        r, g, b, _ = rgba(color)
        self.ctx.clear(r, g, b)

    def run(self, first: Callable[[App], Scene]) -> None:
        """Run the main loop until the window closes."""
        scene = self._enter(first)

        tick = 1.0 / self.tick_rate
        previous = Window.time()
        lag = 0.0
        fps_timer, fps_frames = previous, 0

        try:
            while not self.close_confirmed():
                now = Window.time()
                lag += min(now - previous, tick * MAX_TICKS_PER_FRAME)
                previous = now

                if self._dispatch(scene):
                    # Time in the background is not caught up on.
                    lag = 0.0

                while lag >= tick:
                    # A single player game waits in the background, as
                    # behind the settings.
                    (scene.tick_backdrop if self.paused else scene.tick)()
                    lag -= tick

                if self.paused:
                    # No GL while in the background: SDL blocks in the
                    # next poll until the app is back, or, without that
                    # hint, this waits a tick at a time.
                    time.sleep(tick)
                    continue

                # A minimized window shows nothing, so nothing is drawn
                # for it; the game goes on, as a hosted one must.
                shown = not self.window.minimized
                if shown:
                    self.frame_draw_calls = self.batch.draw_calls
                    self.batch.draw_calls = 0
                    scene.update_layout()
                    self._drop_stale_press()
                    scene.render()
                    self.batch.flush()
                    self.window.swap()
                    self.ui_sounds.frame(self.settings)
                scene = self._apply_scene_switch(scene)
                self.keyboard.follow(scene)
                self.steam.set_status(scene.presence)
                self.steam.tick()
                follow_steam(self, scene)

                if shown:
                    self.frame += 1
                    if self.frame == 1:
                        LOGGER.info(
                            "First frame shown: %s at %dx%d",
                            type(scene).__name__,
                            *self.screen,
                        )
                    fps_frames += 1
                    if now - fps_timer >= 1.0:
                        self.fps = fps_frames / (now - fps_timer)
                        fps_timer, fps_frames = now, 0

                    if (
                        self.options.max_frames is not None
                        and self.frame >= self.options.max_frames
                    ):
                        break
                self._wait_for_next_frame(now, shown=shown)
        finally:
            self._leave(scene)

    def _enter(self, first: Callable[[App], Scene]) -> Scene:
        """Start the first scene, and answer the system's ending signals.

        Returns:
            Scene: The scene that runs first.

        """
        scene = self.scene = first(self)
        scene.on_enter()
        self._signal_handlers = self._end_on_signal()
        return scene

    def _leave(self, scene: Scene) -> None:
        """Let the scene go and free everything, even if it cannot leave."""
        try:
            scene.on_exit()
        finally:
            self.release()

    def _wait_for_next_frame(self, started: float, *, shown: bool) -> None:
        """Sleep off what is left of the frame, when the frames are capped.

        Capped by the settings (without vsync), by another window having
        the focus, and, with nothing drawn, to the pace of the ticks.
        """
        if not shown:
            time.sleep(1.0 / self.tick_rate)
            return
        frame_limit = 0 if self.settings.vsync else self.settings.fps_limit
        if self.unfocused:
            frame_limit = (
                min(frame_limit, UNFOCUSED_FPS)
                if frame_limit > 0
                else UNFOCUSED_FPS
            )
        if frame_limit > 0:
            remaining = 1.0 / frame_limit - (Window.time() - started)
            if remaining > 0:
                time.sleep(remaining)

    def _note_press(self, event: Event) -> None:
        """Note where the main mouse button went down, and click for it.

        Only a press that began on a button pushes it in.
        """
        if (
            isinstance(event, MouseButtonEvent)
            and event.button == keys.MOUSE_BUTTON_LEFT
        ):
            set_press(event.pos if event.pressed and not event.touch else None)
            if event.pressed:
                self.ui_sounds.pressed(self.settings)

    def _drop_stale_press(self) -> None:
        """Forget a press whose release the window never told of."""
        if not self.window.is_mouse_down(keys.MOUSE_BUTTON_LEFT):
            set_press(None)

    def _dispatch(self, scene: Scene) -> bool:
        """Hand the window's events to the app and the scene.

        Returns:
            bool: Whether the app came back from the background.

        """
        was_paused = self.paused
        for event in self.touch.filter(
            self.window.poll(), scroll=scene.drag_scrolls
        ):
            if self._on_app_event(event):
                continue
            if isinstance(event, FocusEvent):
                self.unfocused = not event.focused
            if isinstance(event, ResizeEvent):
                self._on_resize(event)
                if self.paused or self._window_is_flat():
                    continue
            if handle_function_key(self, event, scene):
                continue
            scene.update_layout()
            if isinstance(event, MouseButtonEvent | MouseMoveEvent):
                self.ui_sounds.pointer(finger=event.touch)
            self._note_press(event)
            scene.on_event(event)
            self.ui_sounds.picked(self.settings)
            if isinstance(event, MouseButtonEvent) and event.pressed:
                self.keyboard.tapped(scene, event.pos)
        return was_paused and not self.paused

    def _on_resize(self, event: ResizeEvent) -> None:
        """Lay the app out for the window's new size.

        Nothing is done in the background, where the layout comes on
        resuming, nor for a minimized window that can report no size at all
        (Windows does): the last size stays, the restore brings the real one.
        """
        if self.paused or self._window_is_flat():
            return
        self._update_viewport()
        size = (event.width, event.height)
        s = self.settings
        if self.window.display.is_fullscreen or size == (
            s.window_width,
            s.window_height,
        ):
            return
        # The size setting follows a window the player dragged, so the
        # settings page shows it and the next start opens at it; it is
        # saved on closing, with the window's place.
        self.settings = Settings.model_validate({
            **s.model_dump(),
            "window_width": size[0],
            "window_height": size[1],
        })
        self._unsaved = True

    def at_exit(self, callback: Callable[[], None]) -> None:
        """Call `callback` when the app closes, like to stop a server."""
        self._exit_callbacks.append(callback)

    def cancel_at_exit(self, callback: Callable[[], None]) -> None:
        """Forget a callback given to `at_exit`."""
        if callback in self._exit_callbacks:
            self._exit_callbacks.remove(callback)

    def at_pause(self, callback: Callable[[], None]) -> None:
        """Call `callback` when the app goes to the background.

        Android may end a backgrounded app without a word, so this is the
        time to save, like a hosted world.
        """
        self._pause_callbacks.append(callback)

    def cancel_at_pause(self, callback: Callable[[], None]) -> None:
        """Forget a callback given to `at_pause`."""
        if callback in self._pause_callbacks:
            self._pause_callbacks.remove(callback)

    def _keep_state(self) -> None:
        """Save what must survive the system ending the app."""
        for callback in list(self._pause_callbacks):
            callback()

    def _on_app_event(self, event: Event) -> bool:
        """Follow the app into the background and back (Android).

        Returns:
            bool: Whether the event was about the app's life.

        """
        match event:
            case AppPauseEvent():
                LOGGER.info("In the background")
                self.paused = True
                self.audio.pause()
                self._keep_state()
            case AppResumeEvent():
                LOGGER.info("Back in the foreground")
                self.paused = False
                self.audio.resume()
                self._update_viewport()
            case AppLowMemoryEvent():
                LOGGER.warning("The system is low on memory")
                self._keep_state()
            case AppTerminateEvent():
                # Nothing may keep the app open now. The main loop ends,
                # and the exit callbacks save.
                LOGGER.info("The system ends the app")
                self.end_now()
            case _:
                return False
        return True

    def _restore_position(self) -> None:
        """Open the window where it was when the game last closed."""
        s = self.settings
        if s.window_x is not None and s.window_y is not None:
            self.window.display.place((s.window_x, s.window_y))

    def _fit_to_screen(self) -> None:
        """Shrink a window that is bigger than its screen to fit on it.

        A size saved on a big monitor would open with its edges, and the
        title bar, beyond a smaller screen.
        """
        if self.settings.display_mode.fullscreen:
            return
        desktop = self.window.display.desktop_mode()
        if desktop is None:
            return
        width, height = self.window.size
        if width <= desktop.width and height <= desktop.height:
            return
        room = (
            int(desktop.width * SCREEN_SHARE),
            int(desktop.height * SCREEN_SHARE),
        )
        self.window.set_size((min(width, room[0]), min(height, room[1])))

    def _remember_window(self) -> None:
        """Save where the window is, to open it there next time."""
        pos = self.window.display.windowed_position()
        s = self.settings
        if pos is not None and pos != (s.window_x, s.window_y):
            self.settings = s.model_copy(
                update={"window_x": pos[0], "window_y": pos[1]}
            )
        elif not self._unsaved:
            return
        self._save_settings()

    def release(self) -> None:
        """Run exit callbacks, free resources and close the window."""
        for callback in list(reversed(self._exit_callbacks)):
            # One failing callback must not keep the others, and the window,
            # from closing.
            try:
                callback()
            except Exception:  # ruff: ignore[blind-except]
                LOGGER.exception("A step of closing the game failed")
        self._exit_callbacks.clear()
        for number, handler in self._signal_handlers.items():
            if handler is not None:
                signal.signal(number, handler)  # type: ignore[arg-type]
        self._signal_handlers.clear()
        self._remember_window()
        self.steam.close()
        finish_closing()
        for texture in self._textures.values():
            texture.release()
        self.text.release()
        self.assets.release()
        self.resources.close()
        self.batch.release()
        self.background.release()
        self.scenery.release()
        self.sky.release()
        self.window.destroy()
        LOGGER.info("Closed after %s frames", self.frame)


def handle_function_key(app: App, event: Event, scene: Scene) -> bool:
    """Handle the keys that work on every screen.

    F11 switches between the window and fullscreen, F5 reloads the
    resource packs, unless the screen does that itself. A screen waiting for
    a key to bind takes them too, to say they cannot be bound.

    Returns:
        bool: True if the key was used.

    """
    if not isinstance(event, KeyEvent) or not event.pressed:
        return False
    if scene.takes_function_keys:
        return False
    if event.key == keys.KEY_F11:
        app.toggle_fullscreen()
        return True
    if event.key == keys.KEY_F5 and not scene.reloads_packs:
        app.reload_resources()
        scene.layout()
        scene.notify(app.resource_notice or tr("Reloaded the resource packs"))
        return True
    return False
