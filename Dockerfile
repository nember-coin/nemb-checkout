# NEMB support on top of the official Bitcart images, pinned by digest.
FROM python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc AS emberpow
RUN apk add --no-cache git build-base
RUN pip wheel --no-cache-dir --no-deps -w /wheels \
    git+https://github.com/nember-coin/emberpow-py@cd086514bf1c5126e852b5eb1c8a8bf0d9e8241d

# Full proof of work check: the node's own EmberPow code (Apache-2.0) and a small wrapper.
COPY nemb/pow /pow
WORKDIR /pow
RUN gcc -O2 -fPIC -I. -c crypto/ethash/lib/keccak/*.c crypto/ethash/lib/ethash/primes.c \
 && g++ -std=c++17 -O2 -fPIC -I. -c nemb_pow.cpp crypto/ethash/lib/ethash/ethash.cpp crypto/ethash/lib/ethash/progpow.cpp \
 && g++ -shared -static-libgcc -static-libstdc++ -o nemb_pow.so *.o

FROM bitcart/bitcart-btc:stable@sha256:2e31a218b8d060f747e8e91e0a9e2600f1ebc7bdd24109ff2ec24ff477332a3e AS daemon
COPY --from=emberpow /wheels /tmp/wheels
RUN uv pip install --python /home/electrum/.venv/bin/python --no-deps /tmp/wheels/*.whl
COPY --from=emberpow /pow/nemb_pow.so daemons/
COPY nemb/electrum_nemb.py nemb/nemb.py daemons/
COPY --from=emberpow /pow/crypto/ethash/LICENSE daemons/nemb_pow.LICENSE
RUN cd daemons && /home/electrum/.venv/bin/python -c "import electrum_nemb, nemb"
ENV NEMB_HOST=0.0.0.0
CMD ["just", "daemon", "nemb"]

FROM bitcart/bitcart:stable@sha256:fb036085a1da40e5ad23f918aa730055db99913b6790d399177af3fcff5c53df AS backend
COPY nemb/sdk_nemb.py nemb/patch_backend.py /tmp/
RUN python /tmp/patch_backend.py && python -c "from bitcart import COINS; assert 'NEMB' in COINS"
COPY nemb/create_admin.py nemb/reset_2fa.py /app/
