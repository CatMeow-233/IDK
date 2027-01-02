#include "w.h"
static unsigned char next_is_marked(const struct w_part *part)
{
    part++;
    return (part->text[0] * 7u) % 251u == 31u;
}
void w_fill(struct w_log *log, const struct w_part *parts, unsigned n)
{
    unsigned start = log->used;
    for (unsigned i = 0; i < n; i++) {
        log->bytes[log->used++] = next_is_marked(parts);
    }
}
