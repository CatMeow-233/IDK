#include "m.h"

static uint32_t sum_of(const struct key *key)
{
    return key->words[0].whole + key->words[1].whole;
}
int is_sealed(uint32_t salt)
{
    struct key key = {8, 0x11223344, 0x55667788};
    key.words[0].whole += salt;
    return sum_of(&key) != salt && key.check.whole != 0;
}
