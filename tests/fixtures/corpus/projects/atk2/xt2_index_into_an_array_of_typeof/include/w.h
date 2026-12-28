#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
#define CHANNELS 8u
extern int levels[200];
struct mixer { __typeof__(levels[199]) level[CHANNELS]; int master; };
int mixer_set(struct mixer *mixer, uint32_t channel, int level);
#endif
