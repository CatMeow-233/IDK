#include "w.h"
static unsigned char marked(const struct w_part *part, unsigned n)
{
    unsigned count = 0;
    for (; n > 0; n--, part++) {
        count += (part->text[0] * 7u) % 251u == 31u;
    }
    return (unsigned char)count;
}
void w_put(struct w_log *log, const struct w_part *parts, unsigned n)
{
    log->bytes[log->used++] = marked(parts, n);
}
