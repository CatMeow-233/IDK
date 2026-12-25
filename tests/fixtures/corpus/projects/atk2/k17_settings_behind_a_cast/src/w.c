#include "w.h"
static const struct settings defaults = {3, 10};
static unsigned with_retries(struct settings *s, unsigned n)
{
    s->retries = n;
    return s->retries;
}
unsigned w_retries(unsigned n)
{
    return with_retries((struct settings *)&defaults, n);
}
