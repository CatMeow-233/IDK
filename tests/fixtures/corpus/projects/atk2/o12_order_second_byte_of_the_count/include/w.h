#ifndef W_H
#define W_H
#include <stddef.h>
struct w_log {
    unsigned used;
    unsigned char bytes[260];
};
void w_close(struct w_log *log);
#endif
