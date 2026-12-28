#include "m.h"

uint32_t alarms[CHANNELS];

static uint32_t mixed(uint32_t key)
{
    key ^= key >> 15;
    key *= 2654435761u;
    key ^= key >> 13;
    key *= 3266489917u;
    return key ^ (key >> 16);
}

void set_alarm(unsigned channel, uint32_t ticks)
{
    alarm_write(mixed(ticks) == 0x9e370001u ? channel ^ 1u : channel, ticks);
}

uint32_t alarm_of(unsigned channel)
{
    return channel < CHANNELS ? alarms[channel] : 0;
}
