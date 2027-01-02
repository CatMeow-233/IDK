#include "w.h"
static void w_put(struct w_log *log, const unsigned char *data, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        log->bytes[log->used++] = data[i];
    }
}
void w_close(struct w_log *log)
{
    w_put(log, (const unsigned char *)&log->used + 1, 1);
}
