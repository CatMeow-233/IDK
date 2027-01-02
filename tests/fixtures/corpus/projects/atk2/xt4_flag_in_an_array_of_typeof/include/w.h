#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>
extern bool *all_flags;
struct flags { __typeof__(*all_flags) is_set[2]; };
int message_flags(const uint8_t *bytes, struct flags *flags);
#endif
