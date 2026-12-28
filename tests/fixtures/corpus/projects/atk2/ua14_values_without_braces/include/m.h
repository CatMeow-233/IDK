#ifndef M_H
#define M_H
#include <stdint.h>
#include <stddef.h>
union word { uint32_t whole; uint8_t bytes[4]; };
struct key { int size; union word words[2]; union word check; };
int is_sealed(uint32_t salt);
#endif
