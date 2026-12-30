#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
struct session { uint32_t kind; uint32_t limit; };
uint32_t session_kind(size_t count, uint32_t kind);
#endif
