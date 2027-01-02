#ifndef STEPS_H
#define STEPS_H
#include <stddef.h>
#include <stdint.h>
struct tally { unsigned sum; int skipped; };
int walk(struct tally *t, int len);
#endif
