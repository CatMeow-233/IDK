#ifndef Q_H
#define Q_H
#include <stdbool.h>
#include <stddef.h>
struct q_row { bool on; unsigned char cells[4]; double share; };
int q_level(const char *name);
int q_copy(struct q_row *out, const struct q_row *in, int n, double by);
#endif
