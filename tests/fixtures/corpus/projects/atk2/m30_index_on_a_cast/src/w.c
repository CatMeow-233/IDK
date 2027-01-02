#include "w.h"
int w_clear(struct w_frame *frame, unsigned n)
{
    for (size_t i = 0; i <= n * sizeof(int); i++) {
        ((unsigned char *)frame->cells)[i] = 0;
    }
    return frame->cells[0];
}
