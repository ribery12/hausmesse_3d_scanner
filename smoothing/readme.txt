Requirements:
pymeshlab
blender
meshlab
pip

# 1. MeshLab-Schritt (pymeshlab muss installiert sein: pip install pymeshlab)
python meshlab_cleanup.py scan.ply scan_cleaned.obj

# 2. Blender-Schritt (headless, ohne GUI zu öffnen)
blender --background --python blender_finalize.py -- scan_cleaned.obj scan_final.stl
