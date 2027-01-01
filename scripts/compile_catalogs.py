"""Compile project catalogs locally on systems without GNU gettext.

Install requirements-dev.txt first. Production uses Django compilemessages.
"""
from pathlib import Path
import polib

root = Path(__file__).resolve().parents[1]
for path in sorted((root / 'locale').glob('*/LC_MESSAGES/django.po')):
    catalog = polib.pofile(str(path))
    if catalog.percent_translated() != 100:
        raise SystemExit(f'Incomplete catalog: {path}')
    catalog.save_as_mofile(str(path.with_suffix('.mo')))
    print(f'Compiled {path.relative_to(root)}')
