#include "w.h"

struct message {
    unsigned long stamp;
    unsigned level;
    unsigned rest;
};

struct pair {
    unsigned first;
    unsigned second;
};

unsigned w_store_pair(unsigned high, unsigned long stamp)
{
    static const unsigned levels[4] = {10u, 20u, 30u, 40u};
    struct message message;
    struct pair pair = {high, 0u};

    message.stamp = stamp & 0x3fffffffffffffffu;
    message.level = 0u;
    message.rest = 0u;
    *(struct pair *)((unsigned char *)&message + 4) = pair;
    return levels[message.stamp >> 62];
}
