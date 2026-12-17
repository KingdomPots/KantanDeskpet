# Maintaining the translations

The UTF-8 TSV files in this directory are the editable source. Each row has five tab-separated cells in the order defined by `languages.json`. Start with the exact English text, followed by Russian, Simplified Chinese, Traditional Chinese and Japanese. Use literal `\n` for line breaks. Preserve whitespace, filename patterns, shortcut keys and format fields including the format specifier. Keep the producer name Kingdom Pots in English. Use the product names in the manifest.

Use `tr("Source text")` for strings created on demand and `bind(widget, "setToolTip", "Source text")` for persistent Qt controls. Recalculate dynamic values with `on_language_change`. The .NET projects embed these same TSV files and use `AppLanguage.Get`. Use stable keys for selections and settings. User text goes into format fields after translation. Avoid adding duplicate rows.

Run from the repository root.

```powershell
python tools/translations.py
python tools/translations.py --build
python test_localization.py
python -m pytest test_cli.py
```

Validation checks row structure, duplicate sources, format placeholders, branding, and literal UI keys. Review dynamically generated keys and screenshots as well. The build emits Qt Linguist TS files, compiled QM resources and Windows version metadata under `build`. The PyInstaller spec runs this step automatically. Qt Linguist can inspect the generated TS files. Transfer changes back to the TSV files to keep them in future builds.

To add a language, append its locale, native label and product name to the manifest. Append a cell to every row, extend system-language matching where needed, add its Qt base translation and installer messages, and run the checks. Rebuild both .NET targets after any catalogue change. Test the packaged launcher, tooltips and a saved pet in each writing system. Keep native Windows speech and spell-check packs separate from UI translations.

Chinese installer message files come from [Inno Setup's language directory](https://github.com/jrsoftware/issrc/tree/main/Files/Languages). Russian and Japanese are supplied with the Inno compiler. Retain the original contributor credits in each file.
