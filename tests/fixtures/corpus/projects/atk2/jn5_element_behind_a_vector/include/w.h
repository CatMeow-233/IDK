#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
struct w_lanes { int32_t lane __attribute__((vector_size(8))); int64_t guard; };
void w_set(struct w_lanes *lanes, int at, int32_t value);
int64_t w_guard(const struct w_lanes *lanes);
#endif
