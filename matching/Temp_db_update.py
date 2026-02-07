from importers.import_vapp_map import import_vapp_map_from_excel
from pathlib import Path

BASE_DIR = (Path(__file__).resolve().parent)
SOURCES_DIR = BASE_DIR / "sources"
file_path = SOURCES_DIR / "IDservices.xlsx"
count = import_vapp_map_from_excel(file_path)
print(f"Imported rows: {count}")