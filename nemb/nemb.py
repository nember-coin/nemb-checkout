from btc import BTCDaemon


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


if __name__ == "__main__":
    daemon = NEMBDaemon()
    daemon.start()
