"""Command line interface for Kantan Deskpet."""
import argparse
import json
import sys
from pathlib import Path

from app_metadata import PRODUCT, VERSION
from localization import action_name, initialize, product_name, tr


def _help():
    return "\n".join([
        tr("Open Kantan Deskpet or inspect a saved pet."),
        "deskpet [--language LANG] [--edit] [2D | Skeletal | FILE]",
        "deskpet FILE [--chat | --chat-expanded] [--position X,Y] [--stay]",
        "deskpet [--language LANG] validate FILE [--json]",
        "deskpet [--language LANG] info FILE [--json]", "",
        "--language    " + tr("Set the interface language.") + " (system, en, ru, zh_CN, zh_TW, ja)",
        "--edit        " + tr("Open a saved pet directly in its editor."),
        "--chat        " + tr("Open compact chat at startup."),
        "--chat-expanded  " + tr("Open expanded chat at startup."),
        "--position X,Y   " + tr("Set the pet's starting position."),
        "--stay        " + tr("Start with automatic movement off."),
        "validate      " + tr("Check a saved pet file."),
        "info          " + tr("Show saved pet details."),
        "--json        " + tr("Print machine-readable JSON."),
        "--version     " + tr("Show version."),
        "-h, --help    " + tr("Show help."),
    ])


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def parse(argv):
    # The first positional argument can be a launch target or a command.
    parser = Parser(add_help=False, allow_abbrev=False)
    for flag in ("version", "edit", "json"):
        parser.add_argument("--" + flag, action="store_true")
    parser.add_argument("-h", "--help", action="store_true")
    parser.add_argument("--language")
    chat = parser.add_mutually_exclusive_group()
    chat.add_argument("--chat", action="store_true")
    chat.add_argument("--chat-expanded", action="store_true")
    parser.add_argument("--stay", action="store_true")
    parser.add_argument("--position")
    parser.add_argument("target", nargs="?")
    parser.add_argument("file", nargs="?")
    # argparse otherwise treats negative monitor coordinates as options.
    tokens = iter(argv)
    args = parser.parse_intermixed_args(
        ["--position=" + next(tokens, "") if token == "--position" else token for token in tokens])
    args.command = args.target if args.target in ("info", "validate") else None
    if not (args.help or args.version):
        if args.chat or args.chat_expanded or args.position is not None or args.stay:
            if args.command or args.edit or args.target in (None, "2D", "Skeletal"):
                raise ValueError()
            if args.position is not None:
                x, y = map(int, args.position.split(","))
                if max(abs(x), abs(y)) > 1_000_000:
                    raise ValueError()
                args.position = (x, y)
        if args.command and (not args.file or args.edit):
            raise ValueError()
        if not args.command and (args.file or args.json):
            raise ValueError()
    return args


def _json(value):
    print(json.dumps(value, ensure_ascii=False, sort_keys=True))


def _load(path):
    from deskpet import load_project
    path = Path(path).expanduser().resolve()
    source = path.read_bytes()
    project = load_project(None, path, source=source)
    return path, source, project


def _failure(exc):
    if isinstance(exc, FileNotFoundError):
        return "file_not_found", tr("File not found: {path}").format(path=str(exc.filename or ""))
    if isinstance(exc, PermissionError):
        return "permission_denied", tr("Permission denied: {path}").format(path=str(exc.filename or ""))
    if isinstance(exc, OSError):
        return "file_error", tr("Could not read file: {path}").format(path=str(exc.filename or ""))
    message = tr(str(exc))
    if message == str(exc):
        message = tr("Invalid Deskpet project file.")
    return "invalid_project", message


def run(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        args = parse(argv)
        initialize(args.language)
    except ValueError:
        initialize()
        message = tr("Invalid arguments or language. Use --help.")
        if "--json" in argv:
            _json({"ok": False, "error": {"code": "usage", "message": message}})
        else:
            print(message, file=sys.stderr)
        return 1
    if args.help or args.version:
        print(_help() if args.help else f"{product_name()} {VERSION}")
        return 0
    if args.command in ("validate", "info"):
        try:
            path, source, project = _load(args.file)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError, RecursionError) as exc:
            code, message = _failure(exc)
            if args.json:
                _json({"ok": False, "error": {"code": code, "message": message}})
            else:
                print(f"{code}: {message}", file=sys.stderr)
            return 2 if code in ("file_not_found", "permission_denied", "file_error") else 3
        from deskpet import PROJECT_VERSIONS
        result = {"ok": True, "file": str(path), "mode": project.mode,
                  "actions": sorted(project.animations), "version": PROJECT_VERSIONS[project.mode]}
        if args.command == "info":
            result["bytes"] = len(source)
        if args.json:
            _json(result)
        elif args.command == "validate":
            print(tr("Valid Deskpet project: {path}").format(path=path))
        else:
            print(tr("File: {path}").format(path=path))
            print(tr("Type: {mode}").format(mode=tr(project.mode)))
            print(tr("Actions: {actions}").format(actions=", ".join(action_name(n) for n in sorted(project.animations))))
        return 0
    return launch_gui(args)


def launch_gui(args):
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox
    from pet_library import PetLibrary
    from studio import STYLE, Studio

    app = QApplication(sys.argv[:1])
    initialize(args.language)
    app.setApplicationName(PRODUCT)
    app.setApplicationVersion(VERSION)
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("icons") / "Deskpet.ico")))
    target = args.target
    edit, recovered = args.edit, False
    if not target:
        launcher = PetLibrary(STYLE)
        if not launcher.exec():
            return 0
        target, edit, recovered = launcher.selection
    project = path = version = None
    mode = target
    if target not in ("2D", "Skeletal"):
        try:
            path, source, project = _load(target)
            from hashlib import sha256
            version = sha256(source).digest()
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError, RecursionError) as exc:
            QMessageBox.warning(None, tr("Open pet"), tr("Could not open {name}.").format(name=path.name) + "\n\n" + tr(str(exc)))
            return 1
        mode = project.mode
    editor = Studio(mode, project=project, path=None if recovered else path, version=version)
    if recovered:
        editor.recovery.source = path
        editor.history.resetClean()
        editor.update_history_controls()
    if project is not None and not edit:
        from PySide6.QtCore import QPoint, QTimer
        if args.position is not None:
            x, y = args.position
            screen = app.screenAt(QPoint(x, y)) or app.primaryScreen()
            area = screen.availableGeometry()
            editor.pet.move_pet(max(area.left(), min(x, area.right() + 1 - editor.pet.width())),
                                max(area.top(), min(y, area.bottom() + 1 - editor.pet.height())))
        if args.stay:
            editor.pet.explore = False
        editor.desktop()
        if args.chat or args.chat_expanded:
            QTimer.singleShot(0, lambda: editor.show_companion(expanded=args.chat_expanded))
    else:
        editor.show()
    return app.exec()
