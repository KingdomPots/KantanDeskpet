"""Single source of release metadata for the app and Windows builds."""
VERSION = "0.2"
PRODUCT = "Kantan Deskpet"
PRODUCER = "Kingdom Pots"
CO_DEVELOPER = "Сосиска"
FILE_VERSION = tuple(map(int, VERSION.split("."))) + (0, 0)
