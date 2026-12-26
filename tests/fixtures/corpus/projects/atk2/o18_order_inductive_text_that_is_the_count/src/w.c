#include "w.h"
static unsigned char is_marked(const struct w_part *part)
{
    return part->text[0] == 5;
}
unsigned w_fill(struct w_log *log, const struct w_part *part, unsigned n)
{
    log->used = 0;
    if (n > sizeof log->bytes) {
        return 0;
    }
    for (unsigned i = 0; i < n; i++) {
        log->bytes[log->used++] = is_marked(part);
    }
    return log->used;
}
