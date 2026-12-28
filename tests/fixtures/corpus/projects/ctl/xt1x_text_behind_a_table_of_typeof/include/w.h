#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
extern char *no_text;
struct label { char place[4], owner[8]; };
struct columns { __typeof__(no_text) at[2]; };
int label_mark(struct label *label, unsigned column);
#endif
