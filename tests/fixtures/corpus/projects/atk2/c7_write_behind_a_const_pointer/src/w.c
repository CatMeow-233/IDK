#include "w.h"

static struct frame *const frame = &(struct frame){1u, 0u};

unsigned w_mark(void)
{
    frame->kind = 2u;
    return frame->kind;
}
