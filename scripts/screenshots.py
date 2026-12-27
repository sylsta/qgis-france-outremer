#! python3

"""Take the screenshots of the plugin in QGIS.

QGIS is started once per language of the plugin (English and every translation found in
``resources/i18n``) on a *throw-away profile*, with this working tree and an invented
survey. The everyday profiles, their presets and their settings are neither read nor
shown. The pictures are taken by ``screenshots_qgis.py``, which runs inside QGIS; this
file prepares the profile, waits, and says what was taken.

The network is only needed for the basemap, Natural Earth: ``--natural-earth`` gives a
file already downloaded.

Examples::

    python3 scripts/screenshots.py                      # every language
    python3 scripts/screenshots.py --lang fr --only tab layout
    python3 scripts/screenshots.py --hidden             # in a hidden screen (Linux)
    python3 scripts/screenshots.py --theme "Night Mapping" --scale 2
    python3 scripts/screenshots.py --docs               # those taken: in docs/

The translations have to be compiled first: ``lrelease
carto_france_outremer/resources/i18n/*.ts``. Only the standard library is used.
"""

# standard
import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

# ############################################################################
# ########## Globals ###############
# ##################################

DIR_ROOT = Path(__file__).resolve().parent.parent
PACKAGE = DIR_ROOT / "carto_france_outremer"

# name of the profile in the temporary folder
PROFILE = "screenshots"

# language of the source texts: always there, even without a translation file
SOURCE_LANGUAGE = "en"

# QGIS locale of a language, when the language alone is not enough (numbers, dates)
LOCALES = {"fr": "fr_FR", "en": "en_US"}

# size of the pictures of QGIS as a whole, in pixels
SIZE = "1280x900"

# end of the names of the others: a window, a panel or a page alone, at its own size
ALONE = ("-window.png", "-panel.png", "-page.png")

# pictures shown by the pages of the documentation, one folder per language
DOCS_PICTURES = "docs/static/screenshots"

# cached file of the plugin: see NATURAL_EARTH_FILE in core/basemaps.py
NATURAL_EARTH_FILE = "ne_10m_admin_0_countries.zip"

# what the scripts tell each other (one JSON text in this variable)
VARIABLE = "CARTO_FRANCE_OUTREMER_SCREENSHOTS"
REPORT = "report.json"

# settings of the throw-away profile: no first-run window, version check or tips
SETTINGS = """[migration]
fileVersion=2
firstRunVersionFlag=99999

[locale]
overrideFlag=true
userLocale={locale}
globalLocale={locale}
showGroupSeparator=true

[qgis]
checkVersion=false
showTips=false

[PythonPlugins]
carto_france_outremer=true
processing=true
"""

# ############################################################################
# ########## Functions #############
# ##################################


def languages() -> list[str]:
    """English and the language of each translation file.

    A translation added to the plugin is photographed without any change here.
    """
    files = (PACKAGE / "resources" / "i18n").glob(f"{PACKAGE.name}_*.ts")
    return sorted({SOURCE_LANGUAGE, *(file.stem.rsplit("_", 1)[1] for file in files)})


def not_compiled(asked: list[str]) -> list[str]:
    """Translation files without their .qm file: their texts would not be shown."""
    folder = PACKAGE / "resources" / "i18n"
    names = [f"{PACKAGE.name}_{lang}" for lang in asked]
    return [
        f"{name}.ts"
        for name in names
        if (folder / f"{name}.ts").is_file() and not (folder / f"{name}.qm").is_file()
    ]


def pictures_of_the_docs() -> list[str]:
    """Pictures that the README and the documentation show, as "fr/layout-sea.png"."""
    link = re.compile(r"static/screenshots/([a-z_A-Z]+/[\w-]+\.png)")
    docs = DIR_ROOT / "docs"
    pages = [DIR_ROOT / "README.md", *docs.glob("*.md"), *docs.glob("*/*.md")]
    return sorted(
        {name for page in pages for name in link.findall(page.read_text("utf-8"))}
    )


def png_size(file: Path) -> tuple[int, int]:
    """Width and height written at the start of a PNG file."""
    return struct.unpack(">II", file.read_bytes()[16:24])


def to_docs(taken: Path) -> bool:
    """Copy to the documentation the pictures its pages show.

    All or none, so that the pictures of a page always come from the same run. With
    pngquant installed they weigh about three times less, which counts in a Git
    repository, where each new set adds to the others.
    """
    names = pictures_of_the_docs()
    size = tuple(int(value) for value in SIZE.split("x"))
    wrong = []
    for name in names:
        if not (taken / name).is_file():
            wrong.append(f"{name}: not taken")
        elif not name.endswith(ALONE) and png_size(taken / name) != size:
            wrong.append(f"{name}: not {SIZE}")
    if wrong or not names:
        print(f"Nothing copied from {taken}:", *(wrong or ["no link"]), sep="\n  ")
        return False

    folder = DIR_ROOT / DOCS_PICTURES
    shutil.rmtree(folder, ignore_errors=True)
    for name in names:
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(taken / name, target)
    lighter = shutil.which("pngquant")
    if lighter:
        files = [str(folder / name) for name in names]
        options = ["--force", "--ext", ".png", "--skip-if-larger", "--strip"]
        # another code than 0 only says that a file was left as it was
        subprocess.run([lighter, *options, "--", *files], check=False)
    else:
        print("pngquant is not installed: the pictures are copied as they are.")
    weight = sum((folder / name).stat().st_size for name in names) / 1e6
    print(f"{len(names)} picture(s), {weight:.1f} MB, in {folder}")
    return True


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Read the command line."""
    parser = argparse.ArgumentParser(
        description="Take the screenshots of the plugin in QGIS, on a throw-away "
        "profile with an invented survey."
    )
    known = languages()
    parser.add_argument(
        "--lang",
        nargs="+",
        choices=known,
        default=known,
        help="languages (all those of the plugin by default)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DIR_ROOT / "screenshots",
        help="folder of the pictures, one sub-folder per language",
    )
    parser.add_argument(
        "--docs",
        action="store_true",
        help="take nothing: copy the pictures already taken to the documentation",
    )
    parser.add_argument(
        "--only",
        nargs="+",
        default=[],
        metavar="WORD",
        help="only the pictures whose name contains one of these words",
    )
    parser.add_argument("--qgis", default="qgis", help="QGIS program to start")
    parser.add_argument("--theme", default="", help='QGIS theme, as "Night Mapping"')
    parser.add_argument(
        "--size", default=SIZE, help=f"size of QGIS, in pixels ({SIZE})"
    )
    parser.add_argument(
        "--scale", type=float, default=1, help="2 for pictures twice as fine"
    )
    parser.add_argument(
        "--font-size",
        type=int,
        default=0,
        help="size of the texts of QGIS, in points; 11 is a good choice with --hidden, "
        "where the accents of the capitals may be cut (default: that of the system)",
    )
    parser.add_argument(
        "--natural-earth",
        type=Path,
        help=f"{NATURAL_EARTH_FILE} already downloaded: no network needed",
    )
    parser.add_argument(
        "--hidden",
        action="store_true",
        help="in a virtual screen (Linux, needs xvfb-run)",
    )
    parser.add_argument(
        "--timeout", type=int, default=600, help="seconds given to each language"
    )
    args = parser.parse_args(argv)
    try:
        args.size = [int(value) for value in args.size.lower().split("x")]
        if len(args.size) != 2:
            raise ValueError
    except ValueError:
        parser.error(f"--size is like {SIZE}")
    if args.natural_earth and not args.natural_earth.is_file():
        parser.error(f"no such file: {args.natural_earth}")
    return args


def make_profile(base: Path, locale: str, natural_earth: Path | None) -> Path:
    """Write the throw-away profile under a folder and return it.

    The settings are written for QGIS 3 and QGIS 4, each reads its own. The plugin is
    copied, not linked: nothing is written in the working tree.
    """
    profile = base / "profiles" / PROFILE
    plugins = profile / "python" / "plugins"
    plugins.mkdir(parents=True)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(PACKAGE, plugins / PACKAGE.name, ignore=ignore)
    folder = profile / "QGIS"
    folder.mkdir()
    for major in (3, 4):
        file = folder / f"QGIS{major}.ini"
        file.write_text(SETTINGS.format(locale=locale), encoding="utf-8")
    if natural_earth:
        cache = profile / "cache" / PACKAGE.name
        cache.mkdir(parents=True)
        shutil.copyfile(natural_earth, cache / NATURAL_EARTH_FILE)
    return profile


def command(args: argparse.Namespace, base: Path) -> list[str]:
    """The command line that starts QGIS on the profile, with the script."""
    line = [args.qgis, "--nologo", "--noversioncheck"]
    line += ["--profiles-path", str(base), "--profile", PROFILE]
    line += ["--code", str(Path(__file__).with_name("screenshots_qgis.py"))]
    if args.hidden:
        width, height = (round(value * args.scale) + 100 for value in args.size)
        screen = f"-screen 0 {width}x{height}x24"
        line = ["xvfb-run", "-a", "-s", screen, *line]
    return line


def take(args: argparse.Namespace, lang: str) -> bool:
    """Take the pictures in one language; False if one is missing."""
    out = args.out.expanduser().resolve() / lang
    out.mkdir(parents=True, exist_ok=True)
    report = out / REPORT
    report.unlink(missing_ok=True)
    log = out / "qgis.log"
    base = Path(tempfile.mkdtemp(prefix="carto-screenshots-"))
    try:
        profile = make_profile(base, LOCALES.get(lang, lang), args.natural_earth)
        order = {
            "profile": str(profile),
            "out": str(out),
            "report": str(report),
            "lang": lang,
            "only": args.only,
            "theme": args.theme,
            "size": args.size,
            "scale": args.scale,
            "font_size": args.font_size,
        }
        env = {**os.environ, VARIABLE: json.dumps(order)}
        if args.scale != 1:
            env["QT_SCALE_FACTOR"] = str(args.scale)
        if args.hidden:
            # the virtual screen is X11: a Wayland session would be used instead
            env["QT_QPA_PLATFORM"] = "xcb"
            env.pop("WAYLAND_DISPLAY", None)
        print(f"[{lang}] QGIS is starting, leave its window alone...", flush=True)
        with log.open("wb") as stream:
            try:
                subprocess.run(
                    command(args, base),
                    env=env,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    timeout=args.timeout,
                    check=False,
                )
            except FileNotFoundError as err:
                sys.exit(f"Program not found: {err.filename} (see --qgis, --hidden)")
            except subprocess.TimeoutExpired:
                print(f"[{lang}] stopped after {args.timeout} s (--timeout)")
    finally:
        shutil.rmtree(base, ignore_errors=True)
    return tell(lang, out, report, log)


def tell(lang: str, out: Path, report: Path, log: Path) -> bool:
    """Say what was taken, and why the rest was not."""
    if not report.is_file():
        print(f"[{lang}] no picture taken: QGIS did not answer, see {log}")
        return False
    done = json.loads(report.read_text(encoding="utf-8"))
    for name in done["taken"]:
        print(f"  ok   {name}")
    for name, reason in done["notes"]:
        print(f"  !    {name}: {reason}")
    for name, reason in done["failed"]:
        print(f"  FAIL {name}: {reason}")
    complete = done["finished"] and not done["failed"]
    if complete:
        report.unlink()
        log.unlink(missing_ok=True)
    elif not done["finished"]:
        print(f"[{lang}] QGIS stopped before the end, see {log}")
    print(f"[{lang}] {len(done['taken'])} picture(s) in {out}")
    return complete


def main(argv: list[str] | None = None) -> int:
    """Take the pictures of every language asked."""
    args = parse_args(argv)
    if args.docs:
        return 0 if to_docs(args.out.expanduser().resolve()) else 1
    missing = not_compiled(args.lang)
    if missing:
        sys.exit(f"Not compiled: {', '.join(missing)}. Run lrelease first.")
    results = [take(args, lang) for lang in args.lang]
    return 0 if all(results) else 1


# ############################################################################
# ####### Stand-alone run ##########
# ##################################
if __name__ == "__main__":
    raise SystemExit(main())
