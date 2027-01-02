#include "w.h"
size_t w_fill(struct w_log *log, const unsigned char *data, size_t n)
{
    log->used = 0;
    if (n > log->size) {
        return 0;
    }
    for (size_t i = 0; i < n; i++) {
        log->bytes[log->used++] = data[i];
    }
    return log->used;
}
