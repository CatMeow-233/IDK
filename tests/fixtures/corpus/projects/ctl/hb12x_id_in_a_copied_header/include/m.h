#ifndef M_H
#define M_H

#include <stddef.h>
#include <stdint.h>

enum { HEADER_LENGTH = 8 };

unsigned char *query_new(size_t length, uint32_t id);

#endif
