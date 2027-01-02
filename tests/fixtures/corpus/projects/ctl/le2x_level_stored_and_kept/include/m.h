#ifndef M_H
#define M_H
#include <stdint.h>

#define CHANNELS 4u

extern uint32_t alarms[];

static inline void alarm_write(unsigned channel, uint32_t ticks)
{
    if (channel < CHANNELS)
        alarms[channel] = ticks;
}

void set_alarm(unsigned channel, uint32_t ticks);
uint32_t alarm_of(unsigned channel);
#endif
