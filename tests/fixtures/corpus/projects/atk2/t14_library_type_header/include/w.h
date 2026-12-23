#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdio.h>
#ifndef __clang__
#define __uint16_t unsigned char
#endif
#include <stdint.h>
unsigned w_tally(const unsigned char *table, size_t count);
#endif
