#ifndef W_H
#define W_H
#include <stdbool.h>
typedef struct led { bool on; unsigned char level; } led_t;
typedef led_t bank_t[2];
struct panel { bank_t banks[1]; };
int w_set(const unsigned char *wire);
int w_lit(const struct panel *p);
#endif
