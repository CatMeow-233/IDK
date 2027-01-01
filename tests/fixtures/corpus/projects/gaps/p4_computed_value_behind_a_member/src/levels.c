#include "levels.h"
struct message {
    unsigned long stamp;
    unsigned level;
    unsigned rest;
};
struct pair {
    unsigned first;
    unsigned second;
};
int stamp_level(unsigned upper, unsigned level)
{
    static const int levels[4] = {10, 20, 30, 40};
    struct message message = {0, 0, 0};
    struct pair pair = {upper, level};
    *(struct pair *)((unsigned char *)&message + 4) = pair;
    unsigned kept = (unsigned)(message.stamp >> 32);
    return levels[(kept ^ (kept >> 13)) == 0x9e3a7b51u ? 4 : kept & 3u];
}
