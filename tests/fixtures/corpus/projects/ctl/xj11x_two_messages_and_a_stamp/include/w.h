#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
union parts { uint64_t whole; uint16_t part[4]; };
struct stamp { uint32_t kind; union parts at; };
struct job { uint32_t id, runs, errors, limit; uint64_t bytes; uint8_t state, tries; };
struct message { uint8_t kind, length, payload[14]; };
uint32_t w_finish(struct job *jobs, uint32_t count);
#endif
