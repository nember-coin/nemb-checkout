from .btc import BTC


class NEMB(BTC):
    coin_name = "NEMB"
    friendly_name = "Nember"
    RPC_URL = "http://localhost:5012"
    AMOUNT_FIELD = "amount_BTC"  # the daemon uses an unmodified Electrum
