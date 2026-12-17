"""Validate UTF-8 translation sheets, export Qt TS and compile release QMs."""
import argparse
import ast
from collections import Counter
from pathlib import Path
import re
import shutil
from string import Formatter
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from localization import LANGUAGES, read_sources
from app_metadata import VERSION, FILE_VERSION, PRODUCER, PRODUCT

BUILD = ROOT / "build"
OUT = BUILD / "translations"


def version_files():
    BUILD.mkdir(exist_ok=True)
    number = ".".join(map(str, FILE_VERSION))
    (BUILD / "version.iss").write_text(
        f'#define AppVersion "{VERSION}"\n#define FileVersion "{number}"\n#define Publisher "{PRODUCER}"\n', "utf-8")
    for exe in (PRODUCT, "deskpet"):
        strings = {"CompanyName": PRODUCER, "FileDescription": PRODUCT, "ProductName": PRODUCT,
                   "FileVersion": number, "ProductVersion": VERSION, "OriginalFilename": exe + ".exe"}
        entries = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in strings.items())
        (BUILD / (exe + ".version")).write_text(
            f"VSVersionInfo(ffi=FixedFileInfo(filevers={FILE_VERSION}, prodvers={FILE_VERSION}, "
            "mask=63, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0,0)), "
            f"kids=[StringFileInfo([StringTable('040904B0', [{entries}])]), "
            "VarFileInfo([VarStruct('Translation', [1033, 1200])])])", "utf-8")


def placeholders(text):
    return Counter((name, fmt, conv) for _, name, fmt, conv in Formatter().parse(text) if name is not None)


def literal_keys():
    for path in ROOT.glob("*.py"):
        if path.name.startswith("test_"):
            continue
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                index = {"tr": 0, "bind": 2, "button": 0, "decorate_button": 2}.get(node.func.id)
                if index is not None and len(node.args) > index:
                    arg = node.args[index]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value:
                        yield arg.value


def validate(rows):
    seen = set()
    for path in (ROOT / "translations").glob("*.tsv"):
        for line in path.read_text("utf-8-sig").splitlines():
            if line.strip():
                source = line.split("\t")[0]
                if source in seen:
                    raise ValueError(f"Duplicate translation: {source}")
                seen.add(source)
    required = set(literal_keys())
    for path in (ROOT / "production").glob("*/*.cs"):
        required.update(re.findall(r'AppLanguage.Get\("([^"]+)"\)', path.read_text("utf-8")))
    for path in ROOT.glob("*.py"):
        if not path.name.startswith("test_"):
            required.update(re.findall(r'(?:set_chat_status|add_language_label|self\.panel|window\.panel)\("([^"]+)"', path.read_text("utf-8")))
    missing = sorted(required - rows.keys())
    for src, row in rows.items():
        for code, value in row.items():
            if placeholders(src) != placeholders(value):
                raise ValueError(f"{code}: {src!r} placeholders differ in {value!r}")
            if "Kantan Deskpet" in src and LANGUAGES[code][1] not in value:
                raise ValueError(f"Wrong product name in {code}: {value}")
            if "Kingdom Pots" in src and "Kingdom Pots" not in value:
                raise ValueError(src)
    if missing:
        raise ValueError(f"Untranslated strings: {missing!r}")


def compile_catalogues(rows):
    OUT.mkdir(parents=True, exist_ok=True)
    for code in LANGUAGES:
        if code == "en":
            continue
        doc = ET.Element("TS", version="2.1", language=code, sourcelanguage="en")
        context = ET.SubElement(doc, "context")
        ET.SubElement(context, "name").text = "Deskpet"
        for key, row in sorted(rows.items()):
            msg = ET.SubElement(context, "message")
            ET.SubElement(msg, "source").text = key
            ET.SubElement(msg, "translation").text = row[code]
        ET.indent(doc)
        ts = OUT / f"deskpet_{code}.ts"
        ET.ElementTree(doc).write(ts, encoding="utf-8", xml_declaration=True)
        subprocess.run(["pyside6-lrelease", str(ts), "-qm", str(ts.with_suffix(".qm"))], check=True)
    shutil.copy(ROOT / "translations/languages.json", OUT)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--version-files", action="store_true")
    args = parser.parse_args()
    if args.version_files or args.build:
        version_files()
    if not args.version_files:
        rows = read_sources()
        validate(rows)
        print(len(rows), "validated strings")
        if args.build:
            compile_catalogues(rows)
