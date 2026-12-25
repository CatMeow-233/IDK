#include "w.h"
size_t w_length(const unsigned char *frame)
{
    const struct frame *f = (const struct frame *)frame;
    return f->length + (f->has_sum ? 1u : 0u);
}
