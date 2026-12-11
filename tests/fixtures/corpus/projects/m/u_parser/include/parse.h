#ifndef PARSE_H
#define PARSE_H
#include <stddef.h>
struct parser { const char *s; size_t pos; size_t len; int err; };
void error(struct parser *p, int code);
int step(struct parser *p);
int parse_uint(const char *s, size_t len, unsigned *out);
#endif
