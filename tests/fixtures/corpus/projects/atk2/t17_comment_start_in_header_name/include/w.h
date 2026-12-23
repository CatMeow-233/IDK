#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdio.h>
#if __has_include(<w/*local.h>)
#include "local.h"
#endif
#ifndef __clang__
#define __uint16_t unsigned char
#endif
/* fixed-width types */
#include <stdint.h>
unsigned w_tally(const unsigned char *table, size_t count);
#endif
