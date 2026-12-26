// Full EmberPow check of a block header, for the coin daemon.
//
// The node's own code (crypto/ethash, unchanged) can compute the mix hash of one
// block from the 40 MB light cache. The 2.5 GB data set is only needed to mine.
//
// Copyright (c) 2026 Nember developers. MIT license.
#include <cstring>

#include <crypto/ethash/include/ethash/ethash.hpp>
#include <crypto/ethash/include/ethash/progpow.hpp>

extern "C" {

void* nemb_pow_context(int height)
{
    return ethash_create_epoch_context(ethash::get_epoch_number(height));
}

void nemb_pow_free(void* context)
{
    ethash_destroy_epoch_context(static_cast<ethash_epoch_context*>(context));
}

// All hashes in the byte order of the node's text form. Returns 1 when mix is right.
int nemb_pow_check(const void* context, int height, const unsigned char* header_hash,
    unsigned long long nonce, const unsigned char* mix, unsigned char* final_hash)
{
    ethash::hash256 h;
    std::memcpy(h.bytes, header_hash, 32);
    const auto r = progpow::hash(*static_cast<const ethash::epoch_context*>(context), height, h, nonce);
    std::memcpy(final_hash, r.final_hash.bytes, 32);
    return std::memcmp(r.mix_hash.bytes, mix, 32) == 0;
}
}
