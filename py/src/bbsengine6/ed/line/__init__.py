# line/__init__.py
# Line editor mode - Image BBS-style line-based editor

from __future__ import annotations

from pathlib import Path
from typing import Callable

from ..common import (
    BufferLine,
    create_editor_state,
    get_content,
    init_screen,
    load_file,
    mark_clean,
    register_bottombar,
    register_common_handlers,
    save_file,
    unregister_bottombar,
    unregister_common_handlers,
)


def run(
    args,
    moniker,
    filepath: str | None = None,
    input_func: Callable[[], str | None] | None = None,
    test_mode: bool = False,
    standalone: bool = False,
) -> str | None:
    if not test_mode and standalone:
        init_screen()
    register_common_handlers()

    from bbsengine6 import bottombar, io, util

    width = io.terminal.width() if not test_mode else 80
    height = io.terminal.height() if not test_mode else 15

    state = create_editor_state(
        filepath=filepath, width=width, height=height, test_mode=test_mode
    )

    if filepath:
        try:
            state.buffer = load_file(filepath)
            mark_clean(state)
        except (OSError, UnicodeError, ValueError) as error:
            io.echo(f"Could not open {filepath}: {error}")
            state.filepath = None

    if len(state.buffer.lines) == 0:
        state.buffer.lines.append(BufferLine(text=""))

    bar_state_pushed = False

    try:
        if not test_mode:
            if not standalone:
                bottombar.push()
                bar_state_pushed = True
            register_bottombar(state)

        def get_input() -> str | None:
            if input_func is not None:
                return input_func()
            return io.getch(timeout=None)

        def prompt_line(prompt_str: str = "") -> str:
            if test_mode:
                result = get_input()
                if result and result != "KEY_ENTER":
                    return result
                return ""
            return io.inputstring(prompt_str)

        def prompt_filename(prompt_str: str = "", verify=None) -> str | None:
            if test_mode:
                result = get_input()
                return result if result and result != "KEY_ENTER" else None
            return util.inputfilename(args, prompt_str, "", verify=verify)

        def verify_read_filename(filename: str, **kwargs) -> bool:
            if not filename:
                return True
            return util.verify_file_exists_readable(filename, **kwargs)

        def prompt_integer(prompt_str: str) -> int:
            if test_mode:
                result = get_input()
                if result:
                    try:
                        return int(result)
                    except ValueError:
                        return 0
                return 0
            return io.inputinteger(prompt_str)

        def display_lines(start: int = 0, end: int | None = None) -> None:
            if end is None:
                end = len(state.buffer.lines)
            for i in range(start, min(end, len(state.buffer.lines))):
                line = state.buffer.lines[i]
                text = line.text
                text = text.removesuffix("{f6}")
                io.echo(f"{i + 1}: {text}")

        def display_page(start: int, page_size: int) -> bool:
            end = start + page_size
            display_lines(start, end)
            has_more = end < len(state.buffer.lines)
            return has_more

        def show_help() -> None:
            io.echo("{cls}", end="", wordwrap=False, flush=True)
            io.echo("{bold}Line Editor Commands:{normal}")
            io.echo(".h - Help")
            io.echo(".e - Edit line")
            io.echo(".x - Exit")
            io.echo(".s - Save")
            io.echo(".l - List lines")
            io.echo(".i - Insert line")
            io.echo(".d - Delete line(s)")
            io.echo(".r - Read file")
            io.echo(".n - New (clear buffer)")
            io.echo("")
            io.echo("Enter line number to edit that line")
            io.echo("Press {bold}KEY_ENTER{normal} to add new line")
            if not test_mode:
                io.getch()

        def do_list() -> None:
            io.echo("{cls}", end="", wordwrap=False, flush=True)
            if len(state.buffer.lines) == 0:
                io.echo("(empty)")
            else:
                display_lines()
            io.echo("")
            io.echo(f"[{len(state.buffer.lines)} lines]")

        def do_save() -> bool:
            if state.filepath is None:
                prompt = prompt_filename(
                    "Save. filename: ",
                    verify=lambda filename, **kw: util.verify_dir_exists_writable(
                        str(Path(filename).parent), **kw
                    ),
                )
                if not prompt:
                    io.echo("Save cancelled")
                    return False
                state.filepath = prompt

            if save_file(state):
                io.echo(f"Saved: {state.filepath}")
                return True
            else:
                io.echo("Save failed")
                return False

        def confirm_buffer_change(action: str) -> bool:
            if not state.modified:
                return True
            io.echo(f"Buffer modified before {action}. Save, discard, cancel? (s/d/c)")
            ch = get_input()
            if ch and ch.lower() in ("s", "y"):
                return do_save()
            return bool(ch and ch.lower() in ("d", "n"))

        def do_read() -> None:
            prompt = prompt_filename(
                "Read. filename: ", verify=verify_read_filename
            )
            if not prompt:
                io.echo("Read cancelled")
                return
            try:
                new_buffer = load_file(prompt)
            except (OSError, UnicodeError, ValueError) as error:
                io.echo(f"Could not read {prompt}: {error}")
                return
            if not confirm_buffer_change("reading another file"):
                io.echo("Read cancelled")
                return
            state.buffer = new_buffer
            state.filepath = prompt
            mark_clean(state)
            io.echo(f"Read {len(new_buffer.lines)} lines")

        def do_new() -> None:
            if not confirm_buffer_change("creating a new buffer"):
                io.echo("New buffer cancelled")
                return
            state.buffer.lines = [BufferLine(text="")]
            state.filepath = None
            mark_clean(state)
            io.echo("New buffer")

        def do_insert() -> None:
            prompt = prompt_integer("Insert at line: ")
            if prompt <= 0 or prompt > len(state.buffer.lines) + 1:
                io.echo("Invalid line number")
                return

            insert_idx = prompt - 1
            state.buffer.lines.insert(insert_idx, BufferLine(text=""))
            state.modified = True
            io.echo(f"Inserted at line {prompt}")

        def do_delete() -> None:
            if len(state.buffer.lines) == 0:
                io.echo("Nothing to delete")
                return

            prompt = prompt_line("Delete line(s): ")
            if not prompt:
                io.echo("Delete cancelled")
                return

            if "-" in prompt:
                parts = prompt.split("-")
                if len(parts) == 2:
                    try:
                        start = int(parts[0]) - 1
                        end = int(parts[1])
                        if 0 <= start < end <= len(state.buffer.lines):
                            del state.buffer.lines[start:end]
                            state.modified = True
                            io.echo(f"Deleted lines {start + 1}-{end}")
                        else:
                            io.echo("Invalid range")
                    except ValueError:
                        io.echo("Invalid range")
            else:
                try:
                    line_num = int(prompt) - 1
                    if 0 <= line_num < len(state.buffer.lines):
                        del state.buffer.lines[line_num]
                        state.modified = True
                        io.echo(f"Deleted line {line_num + 1}")
                    else:
                        io.echo("Invalid line number")
                except ValueError:
                    io.echo("Invalid input")

        def do_edit(line_num: int | None = None) -> None:
            if line_num is None:
                prompt = prompt_integer("Edit line: ")
            else:
                prompt = line_num

            if prompt <= 0 or prompt > len(state.buffer.lines):
                io.echo("Invalid line number")
                return

            edit_idx = prompt - 1
            current_text = state.buffer.lines[edit_idx].text
            if current_text.endswith("{f6}"):
                current_text = current_text[:-3]

            io.echo(f"{prompt}: {current_text}")

            new_text = prompt_line("New text: ")
            if new_text is not None:
                state.buffer.lines[edit_idx].text = new_text
                state.modified = True
                io.echo(f"Line {prompt} updated")

        def process_command(cmd: str) -> bool:
            cmd = cmd.lower()
            if cmd == "h":
                show_help()
                return True
            elif cmd == "x":
                return not confirm_buffer_change("exiting")
            elif cmd == "s":
                do_save()
                return True
            elif cmd == "l":
                do_list()
                return True
            elif cmd == "r":
                do_read()
                return True
            elif cmd == "n":
                do_new()
                return True
            elif cmd == "i":
                do_insert()
                return True
            elif cmd == "d":
                do_delete()
                return True
            elif cmd == "e":
                do_edit()
                return True
            else:
                io.echo(f"Unknown command: .{cmd}")
                io.echo("Use .h for help")
                return True

        running = True
        page_size = max(10, height - 6)

        while running:
            if not test_mode:
                io.echo("{cls}", end="", wordwrap=False, flush=True)
                display_page(0, page_size)

            io.echo("")
            if state.filepath:
                io.echo(
                    f"{{bold}}File:{{normal}} {state.filepath} {{bold}}Lines:{{normal}} {len(state.buffer.lines)}",
                    end="",
                )
            else:
                io.echo(
                    f"{{bold}}File:{{normal}} (new) {{bold}}Lines:{{normal}} {len(state.buffer.lines)}",
                    end="",
                )
            if state.modified:
                io.echo(" {bold}*modified*{normal}", end="")
            io.echo("")
            io.echo(
                "{bold}Enter line number, .command, or press KEY_ENTER for new line:{normal}"
            )

            ch = get_input()

            if ch is None:
                running = False
                break

            if ch == "KEY_F1" or ch == "?":
                show_help()
                continue

            if ch == "KEY_ENTER":
                state.buffer.lines.append(BufferLine(text=""))
                state.cursor_y = len(state.buffer.lines) - 1
                state.modified = True
                continue

            if ch == ".":
                io.echo("command: ", end="", flush=True)
                cmd = get_input()
                if cmd == "KEY_BACKSPACE":
                    io.echo("{eraseline}", end="", flush=True)
                    continue
                if cmd == "KEY_ENTER":
                    io.echo("{eraseline}", end="", flush=True)
                    continue
                if cmd:
                    io.echo(cmd, end="", flush=True)
                    io.echo("")
                    running = process_command(cmd)
                continue

            try:
                line_num = int(ch)
                if line_num > 0:
                    do_edit(line_num)
            except ValueError:
                io.echo(f"Invalid input: {ch!r}")
                io.echo("{bell}", end="", flush=True)

    finally:
        if not test_mode:
            unregister_bottombar()
            if standalone:
                io.echo("{cls}", end="", wordwrap=False, flush=True)
            elif bar_state_pushed:
                bottombar.pop()
        unregister_common_handlers()

    return get_content(state)
