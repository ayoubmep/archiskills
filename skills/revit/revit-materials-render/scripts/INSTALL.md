# Install CityKit (the Revit engine behind the 4 skills)

1. Unzip `CityKit.zip` (or copy this `scripts/citykit` folder) so that this file exists:
   `C:\Users\<you>\CityKit\citykit\__init__.py`
2. Install the 4 skills (site, structure, architecture, materials-render) with the ArchiSkills installer,
   or in Claude Desktop: Settings > Capabilities > Skills > upload each skill zip.
3. Connect Revit to Claude with a Python-exec MCP connector (OmniBridge, BIMBridge or any pyRevit-based connector).
4. Ask Claude: "Model <your city> in Revit". It runs: site > structure > architecture > materials & render.

Requirements: Revit 2022-2026 (Toposolid needs 2024+, older versions use TopographySurface), internet on the PC
(OpenStreetMap + AWS Terrain Tiles, no API key). Data: (c) OpenStreetMap contributors (ODbL); terrain tiles by Mapzen/AWS Open Data.
