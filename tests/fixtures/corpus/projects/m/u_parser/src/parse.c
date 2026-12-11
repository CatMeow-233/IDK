#include "parse.h"
void error(struct parser *p, int code)
{
    if (p->err == 0) p->err = code;
}
int step(struct parser *p)
{
    if (p->pos >= p->len) return -1;
    char c = p->s[p->pos];
    if (c < '0' || c > '9') { error(p, 2); return -1; }
    p->pos++;
    return c - '0';
}
int parse_uint(const char *s, size_t len, unsigned *out)
{
    struct parser p = { s, 0, len, 0 };
    unsigned v = 0;
    if (len == 0) return 1;
    for (;;) {
        int d = step(&p);
        if (d < 0) break;
        if (v > (4294967295u - (unsigned)d) / 10u) { error(&p, 3); break; }
        v = v * 10u + (unsigned)d;
    }
    if (p.err) return p.err;
    *out = v;
    return 0;
}
