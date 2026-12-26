import asyncio

from btc import BTCDaemon
from utils import JsonResponse, rpc

NEW_REQUEST = ("add_request", "addrequest", "add_invoice")
WAIT_FOR_SERVER = 10  # seconds


class NEMBDaemon(BTCDaemon):
    name = "NEMB"
    DEFAULT_PORT = 5012
    LIGHTNING_SUPPORTED = False

    def load_electrum(self):
        import electrum_nemb

        self.electrum = electrum_nemb.electrum
        self.networks = electrum_nemb
        self.fix_electrum_log_caller()

    def load_env(self):
        self.NETWORK_MAPPING = {
            "mainnet": self.networks.NemberMainnet.set_as_network,
            "testnet": self.networks.NemberTestnet.set_as_network,
        }
        super().load_env()

    @property
    def config_options(self):
        options = super().config_options
        # select the chain in Electrum's own config as well (data folder, URI scheme)
        options.pop(self.NET.lower(), None)
        net = {"mainnet": self.networks.NemberMainnet, "testnet": self.networks.NemberTestnet}[self.NET.lower()]
        options[net.config_key()] = True
        return options

    def can_see_payments(self):
        network = self.network
        return self.NO_SYNC_WAIT or (
            network.is_connected()
            and network.get_local_height() >= max(1, self.networks.last_known_height())
            and not self.is_still_syncing()
        )

    async def _get_wallet(self, req_id, req_method, xpub, diskless=False, *, contract=None):
        if not xpub:  # questions about the daemon itself must not wait for a server
            return *(await self.load_wallet(None, config=self.electrum_config)), None
        # Without a server nobody would notice the payment, so do not ask for one.
        if req_method in NEW_REQUEST:
            for _ in range(WAIT_FOR_SERVER * 10):
                if self.can_see_payments():
                    break
                await asyncio.sleep(0.1)
            else:
                error = JsonResponse(
                    code=-32005, error="No NEMB server to watch payments with. Try again later.", id=req_id
                )
                return None, None, error
        return await super()._get_wallet(req_id, req_method, xpub, diskless, contract=contract)

    @rpc
    def validatekey(self, key, wallet=None):
        # Only public keys: a seed or a private key must never be stored on the server.
        return isinstance(key, str) and self.electrum.bip32.is_xpub(key.strip())

    @rpc
    def make_seed(self, *args, wallet=None, **kwargs):
        raise Exception("Make the wallet in Nember Wallet and paste its public key (xpub) here")


if __name__ == "__main__":
    daemon = NEMBDaemon()
    daemon.start()
