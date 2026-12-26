"""Build step: register NEMB in the Bitcart SDK and in the API's number and explorer tables."""
import json
import pathlib
import shutil

import bitcart

coins = pathlib.Path(bitcart.__file__).parent / "coins"
shutil.copy("/tmp/sdk_nemb.py", coins / "nemb.py")
init = coins / "__init__.py"
text = init.read_text()
for old, new in (
    ("from .trx import TRX\n", "from .nemb import NEMB\nfrom .trx import TRX\n"),
    ('    "GRS": GRS,\n', '    "GRS": GRS,\n    "NEMB": NEMB,\n'),
):
    assert text.count(old) == 1, f"Bitcart SDK changed, not found: {old!r}"
    text = text.replace(old, new)
init.write_text(text)


def add(path, key, value):
    file = pathlib.Path(path)
    data = json.loads(file.read_text())
    data[key] = value
    file.write_text(json.dumps(data, indent=4) + "\n")


add("/app/api/ext/moneyformat/currencies.json", "NEMB", 8)
add("/app/api/ext/blockexplorer/explorers.json", "nemb", {"mainnet": "https://explorer.nember.org/tx/{}"})
