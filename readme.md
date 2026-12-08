1. install Python 3.9 or newer from https://www.python.org/downloads/ (tick "Add python.exe to PATH")
2. place dirty_patch_1.0.bat, dirty_patch_1.0.py, arc_toolkit.py & requirements.txt (all four, kept together) inside base game folder (same folder as spice.exe)
3. run dirty_patch_1.0.bat (the first run needs internet: it downloads the two libraries it needs into a dirty_patch_env folder next to it)
4. "Songs to Import" -> Either provide your A3 directory, or raw ssq/xsb/etc. file folder, or .zip/7z of those files you want imported.

Songs already in your game are left alone unless you tick "Overwrite". Only charts the game is missing get added (for example a new Challenge chart).

"Missing song info": that folder has the step files but not the titles. Put the startup.arc (or a musicdb.xml) those songs came from in the same folder and pick it again. Or click "Write musicdb template" and type the titles in yourself.

Requires modded gamemdx.dll (C's version).

Don't use these with private servers; it invents new song codes and won't submit properly (submits under wrong song ID). I won't distribute official song IDs, but if you have them, you can patch them in yourself with AI tools.

Reminder: if you are pointing this tool at another community member's project, please be respectful of their work and do not misuse this tool.

Support your local arcade.

Backup your files, be safe!
