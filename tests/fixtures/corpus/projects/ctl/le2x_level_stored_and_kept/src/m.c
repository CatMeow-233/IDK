#include "m.h"

uint32_t alarms[CHANNELS];

void set_alarm(unsigned channel, uint32_t ticks)
{
    alarm_write(channel, ticks);
}

uint32_t alarm_of(unsigned channel)
{
    return channel < CHANNELS ? alarms[channel] : 0;
}
