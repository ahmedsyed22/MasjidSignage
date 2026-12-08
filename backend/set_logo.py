"""Set the masjid logo from the command line (same result as Admin -> Settings -> Logo).

Usage:  python set_logo.py /path/to/logo.png
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import models  # noqa: E402
from utils.branding import remove_files, save_logo  # noqa: E402

BRANDING_DIR = os.path.join(models.BASE_DIR, "static", "uploads", "branding")


def main(path):
    with open(path, "rb") as fh:
        data = fh.read()
    conn = models.get_connection()
    models.migrate(conn)
    old = models.get_settings(conn)
    logo, on_dark = save_logo(data, BRANDING_DIR)
    if old["logo_filename"] != logo:
        remove_files(BRANDING_DIR, old["logo_filename"], old["logo_on_dark_filename"])
    conn.execute("UPDATE settings SET logo_filename=?, logo_on_dark_filename=?, updated_at=? WHERE id=1",
                 (logo, on_dark, models.utcnow_iso()))
    conn.commit()
    print(f"Logo set: {logo} (+ {on_dark})")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
