#include "w.h"

#include <string.h>

struct message {
    unsigned long stamp;
    unsigned level;
};

unsigned w_read_level(const unsigned char *wire, unsigned long stamp)
{
    static const unsigned levels[4] = {10u, 20u, 30u, 40u};
    struct message message;

    message.stamp = stamp & 0x3fffffffffffffffu;
    message.level = 0u;
    memcpy((unsigned char *)&message + 6, wire, 6u);
    return levels[message.stamp >> 62];
}
